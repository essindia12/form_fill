# erp_ai/app/routes/voice.py
"""
Voice WebSocket Route.
Manages full-duplex WebSocket connection `/chat/voice` to handle:
1. Streaming binary PCM from microphone.
2. Voice Activity Detection (VAD) via Silero VAD.
3. User interruption (barge-in) detection.
4. Language Graph (LangGraph) execution.
5. Kokoro-82M TTS streaming + Web Speech API fallback.
"""

import asyncio
import io
import json
import wave
import httpx
import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app.voice.session_manager import VoiceSession, STT_SERVICE_URL
from app.voice.vad_processor import SileroVADProcessor
from app.voice.audio_queues import AudioBuffer
from mcp_server.tools.session_tools import save_conversation_context

router = APIRouter()

VAD_PROCESSOR = SileroVADProcessor()

async def transcribe_audio(session: VoiceSession, wav_bytes: bytes) -> str:
    """Sends audio bytes to self-hosted STT container. Falls back to mock text if offline."""
    try:
        files = {"file": ("audio.wav", wav_bytes, "audio/wav")}
        response = await session.http_client.post(
            f"{STT_SERVICE_URL}/transcribe",
            files=files,
            timeout=5.0
        )
        if response.status_code == 200:
            return response.json().get("text", "").strip()
    except Exception as e:
        # Silently log warning internally, do not crash the WebSocket gateway
        print(f"STT Service connection failed or offline ({STT_SERVICE_URL}): {e}")
        await session.send_log("ERROR", "STT Service is offline. Please enable 'Browser Speech Recognition' in settings.")
    
    # Return empty string so we do not trigger mock actions when offline
    return ""

def create_wav_bytes(pcm_frames: list) -> bytes:
    """Wraps raw 16kHz 16-bit mono PCM frames into a WAV byte stream."""
    wav_io = io.BytesIO()
    with wave.open(wav_io, 'wb') as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)  # 16-bit
        wav_file.setframerate(16000)
        wav_file.writeframes(b"".join(pcm_frames))
    return wav_io.getvalue()

async def synthesize_and_send_audio(session: VoiceSession, text: str):
    """Synthesizes the given text string using the TTS service and sends it over WebSocket."""
    async for chunk in session.synthesize_voice_stream(text):
        if session.interrupted:
            break
        try:
            # Convert 16-bit PCM binary chunks into Float32 arrays for web playback
            pcm_16 = np.frombuffer(chunk, dtype=np.int16)
            pcm_32 = pcm_16.astype(np.float32) / 32768.0
            await session.websocket.send_json({
                "event": "audio",
                "pcm": pcm_32.tolist()
            })
        except Exception as e:
            print(f"Error converting audio output chunk: {e}")

async def run_agent_execution(session: VoiceSession, transcription: str):
    """Handles agent graph invocation and streams response tokens + synthesized voice chunks."""
    session.is_speaking_out = True
    sentence_buffer = ""
    
    try:
        async for token in session.run_agent_stream(transcription):
            if session.interrupted:
                break
            
            # Send text token immediately to the client
            await session.websocket.send_json({
                "event": "token",
                "text": token
            })
            
            sentence_buffer += token
            # Trigger TTS per clause/sentence to optimize latency and natural phrasing
            if any(char in token for char in ['.', '?', '!', '\n']):
                text_to_speak = sentence_buffer.strip()
                if text_to_speak:
                    await synthesize_and_send_audio(session, text_to_speak)
                sentence_buffer = ""
        
        # Process remaining tokens in buffer
        if not session.interrupted:
            text_to_speak = sentence_buffer.strip()
            if text_to_speak:
                await synthesize_and_send_audio(session, text_to_speak)
            # Notify the client that agent generation is done
            await session.websocket.send_json({"event": "agent_done"})
                
    except asyncio.CancelledError:
        print(f"[{session.session_id}] Agent task cancelled due to barge-in.")
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        await session.send_log("ERROR", f"Failed agent generation: {e}")
    finally:
        session.is_speaking_out = False

async def handle_incoming(websocket: WebSocket, session: VoiceSession, audio_buffer: AudioBuffer):
    """Listens for raw bytes or control JSON frames from the WebSocket client."""
    try:
        while True:
            # Receive message frame
            message = await websocket.receive()
            
            # Handle binary PCM audio data from mic
            if "bytes" in message:
                data = message["bytes"]
                if data:
                    audio_buffer.extend(data)
                    
            # Handle JSON control frames (e.g. Browser transcription or Session Resets)
            elif "text" in message:
                text_data = message["text"]
                try:
                    payload = json.loads(text_data)
                    event = payload.get("event")
                    
                    if event == "ping":
                        await websocket.send_json({"event": "pong"})
                        
                    elif event == "browser_transcript":
                        text = payload.get("text", "").strip()
                        if text:
                            await session.send_log("STT", f"Browser Transcribed: '{text}'")
                            await websocket.send_json({"event": "user_transcript", "text": text})
                            await session.transcription_queue.put(text)
                            
                    elif event == "reset":
                        # Clear context state in database
                        await save_conversation_context(session.session_id, {})
                        await session.send_log("SYSTEM", "Conversation state database cleared.")
                        await websocket.send_json({"event": "reset_done"})
                        
                    elif event == "interrupt":
                        # Client-side initiated interrupt
                        await session.interrupt()
                        
                    elif event == "bargein_toggle":
                        session.bargein_enabled = bool(payload.get("enabled", True))
                        status = "enabled" if session.bargein_enabled else "disabled"
                        await session.send_log("SYSTEM", f"User barge-in {status}.")
                        
                except Exception as je:
                    await session.send_log("ERROR", f"Error parsing control message: {je}")
                    
    except WebSocketDisconnect:
        print(f"[{session.session_id}] WebSocket disconnected in receive loop.")
    except Exception as e:
        print(f"[{session.session_id}] Receive loop error: {e}")

async def handle_outgoing(websocket: WebSocket, session: VoiceSession):
    """Waits for transcriptions and triggers graph runs."""
    try:
        while True:
            transcription = await session.transcription_queue.get()
            if not transcription:
                continue
            
            # Run LangGraph Agent + TTS streaming in a cancelable task
            session.current_agent_task = asyncio.create_task(
                run_agent_execution(session, transcription)
            )
            try:
                await session.current_agent_task
            except asyncio.CancelledError:
                print(f"[{session.session_id}] Active response task canceled.")
            finally:
                session.current_agent_task = None
                
    except WebSocketDisconnect:
        print(f"[{session.session_id}] WebSocket disconnected in playback loop.")
    except Exception as e:
        print(f"[{session.session_id}] Playback loop error: {e}")

async def run_vad_processor(session: VoiceSession, audio_buffer: AudioBuffer):
    """Background task processing PCM slices, maintaining VAD state, and forwarding to STT."""
    is_speaking = False
    speech_frames_count = 0
    silence_frames_count = 0
    speech_buffer = []

    try:
        while True:
            # Fetch next 32ms aligned raw PCM frame
            frame = await audio_buffer.get_frame()
            if not frame:
                await asyncio.sleep(0.01)
                continue
            
            # Check for speech activity
            prob = VAD_PROCESSOR.process_frame(frame)
            is_speech_frame = prob >= VAD_PROCESSOR.threshold
            
            if is_speech_frame:
                speech_frames_count += 1
                silence_frames_count = 0
                
                # Check for speech start threshold (5 consecutive frames = 160ms)
                if not is_speaking and speech_frames_count >= 5:
                    is_speaking = True
                    await session.send_log("VAD", "Speech started.")
                    
                    # Interruption Check: if agent is currently speaking and barge-in is enabled, interrupt
                    if session.is_speaking_out and session.bargein_enabled:
                        await session.interrupt()
                    
                    speech_buffer = []
            else:
                silence_frames_count += 1
                speech_frames_count = 0
                
                # Check for speech end threshold (30 consecutive silence frames = 960ms)
                if is_speaking and silence_frames_count >= 30:
                    is_speaking = False
                    await session.send_log("VAD", "Silence detected. Compiling speech segment...")
                    
                    if speech_buffer:
                        wav_bytes = create_wav_bytes(speech_buffer)
                        await session.send_log("STT", "Transcribing speech segment...")
                        text = await transcribe_audio(session, wav_bytes)
                        if text:
                            await session.send_log("STT", f"Server Transcribed: '{text}'")
                            await session.websocket.send_json({"event": "user_transcript", "text": text})
                            await session.transcription_queue.put(text)
                        speech_buffer = []
            
            if is_speaking:
                speech_buffer.append(frame)
                
    except asyncio.CancelledError:
        pass
    except Exception as e:
        print(f"[{session.session_id}] VAD loop error: {e}")
        await session.send_log("ERROR", f"VAD processing error: {e}")

@router.websocket("/chat/voice")
async def voice_chat_endpoint(websocket: WebSocket):
    await websocket.accept()
    
    # Initialize connection state and processor
    session = VoiceSession(websocket)
    audio_buffer = AudioBuffer()
    VAD_PROCESSOR.reset_states()
    
    await session.send_log("SYSTEM", "Voice connection established.")
    
    # Run concurrent loops
    receive_task = asyncio.create_task(handle_incoming(websocket, session, audio_buffer))
    playback_task = asyncio.create_task(handle_outgoing(websocket, session))
    vad_task = asyncio.create_task(run_vad_processor(session, audio_buffer))
    
    try:
        await asyncio.gather(receive_task, playback_task, vad_task)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        print(f"[{session.session_id}] WebSocket handler exception: {e}")
    finally:
        receive_task.cancel()
        playback_task.cancel()
        vad_task.cancel()
        await session.cleanup()
