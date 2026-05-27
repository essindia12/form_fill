# erp_ai/tests/test_voice.py
"""
Unit tests for Real-Time Voice Mode components.
Tests:
- AudioBuffer chunking and queues.
- SileroVADProcessor recurrent VAD inference (mocked).
- WebSocket gateway connectivity and ping/pong control events.
"""

import os
import pytest
import numpy as np
from unittest.mock import MagicMock, patch

# Configure test environment
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_voice_db.db"
os.environ["GEMINI_API_KEY"] = "mock-key"

from fastapi.testclient import TestClient
from app.main import app
from app.voice.audio_queues import AudioBuffer
from app.voice.vad_processor import SileroVADProcessor
from database.db import async_engine

@pytest.fixture(scope="module", autouse=True)
def clean_voice_db():
    """Clean up test database engines and files on teardown."""
    yield
    import asyncio
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    
    if loop.is_running():
        async def close_engine():
            await async_engine.dispose()
        loop.create_task(close_engine())
    else:
        loop.run_until_complete(async_engine.dispose())
        
    for ext in ["", "-journal", "-shm", "-wal"]:
        path = f"./test_voice_db.db{ext}"
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass

@pytest.fixture
def client():
    """FastAPI TestClient with lifespan events executed."""
    with TestClient(app) as c:
        yield c

def test_audio_buffer_chunking():
    """Verify that AudioBuffer properly aggregates byte fragments into aligned 32ms frames (1024 bytes)."""
    # 512 samples at 16-bit PCM = 1024 bytes per frame
    buf = AudioBuffer(frame_size_samples=512)
    
    # Push partial bytes (not enough for a frame)
    buf.extend(b"\x00" * 500)
    assert buf.queue.qsize() == 0
    
    # Push remainder to complete first frame, and start a second frame
    buf.extend(b"\x00" * (1024 - 500 + 400))
    assert buf.queue.qsize() == 1
    
    # Push remaining bytes to complete second frame
    buf.extend(b"\x00" * 624)
    assert buf.queue.qsize() == 2

@patch("onnxruntime.InferenceSession")
def test_vad_processor_mocked(mock_session_class):
    """Verify VAD processor executes ONNX model with correct recurrent tensor inputs."""
    # Mock the ONNX InferenceSession instance and outputs
    mock_session = MagicMock()
    mock_session_class.return_value = mock_session
    
    # Silero VAD v5 output signature: [prob, new_h, new_c]
    dummy_prob = np.array([[0.8]], dtype=np.float32)
    dummy_h = np.zeros((2, 1, 64), dtype=np.float32)
    dummy_c = np.zeros((2, 1, 64), dtype=np.float32)
    mock_session.run.return_value = (dummy_prob, dummy_h, dummy_c)
    
    # Setup VAD processor with a mock path
    processor = SileroVADProcessor(model_path="dummy_path.onnx", threshold=0.6)
    
    # Mock model check so it doesn't download during testing
    with patch.object(processor, "_ensure_model_exists") as mock_ensure:
        # Create a dummy 512-sample mono PCM frame (1024 bytes)
        dummy_frame = b"\x00" * 1024
        
        # Test probability calculation
        prob = processor.process_frame(dummy_frame)
        assert pytest.approx(prob) == 0.8
        
        # Ensure correct tensor mapping is used
        mock_session.run.assert_called_once()
        args, kwargs = mock_session.run.call_args
        assert args[0] == ["prob", "new_h", "new_c"]
        inputs = args[1]
        assert "x" in inputs
        assert "h" in inputs
        assert "c" in inputs
        assert "sr" not in inputs  # Ensure sample rate parameter is not fed to VAD v5
        
        # Reset mock and verify is_speech wrapper
        mock_session.run.reset_mock()
        assert processor.is_speech(dummy_frame) is True
        mock_session.run.assert_called_once()

def test_voice_websocket_gateway(client):
    """Verify WebSocket handshake, active connection, and ping/pong control handling."""
    # Mock VAD processing to return no speech (0.0 prob) to prevent STT triggering during WebSocket testing
    with patch("app.routes.voice.VAD_PROCESSOR") as mock_vad:
        mock_vad.process_frame.return_value = 0.0
        mock_vad.threshold = 0.6
        mock_vad.reset_states = MagicMock()
        
        # Connect to WebSocket endpoint
        with client.websocket_connect("/chat/voice") as websocket:
            # 1. Check startup logs
            data = websocket.receive_json()
            assert data["event"] == "log"
            assert "Voice connection established" in data["message"]
            
            # 2. Test ping/pong control frames
            websocket.send_json({"event": "ping"})
            pong_response = websocket.receive_json()
            print("DEBUG: RECEIVED EVENT:", pong_response)
            assert pong_response["event"] == "pong"
            
            # 3. Test reset session control frames
            websocket.send_json({"event": "reset"})
            reset_response = websocket.receive_json()
            assert reset_response["event"] == "log"  # Log confirmation
            assert "state database cleared" in reset_response["message"]
            
            reset_done = websocket.receive_json()
            assert reset_done["event"] == "reset_done"
