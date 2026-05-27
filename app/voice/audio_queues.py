# erp_ai/app/voice/audio_queues.py
"""
Audio Queue Buffer.
Accumulates incoming raw PCM bytes from the WebSocket and outputs aligned 32ms frames for VAD processing.
"""

import asyncio

class AudioBuffer:
    def __init__(self, frame_size_samples: int = 512):
        self.frame_size_samples = frame_size_samples
        self.frame_size_bytes = frame_size_samples * 2  # 16-bit PCM = 2 bytes per sample
        self.buffer = bytearray()
        self.queue = asyncio.Queue()

    def extend(self, data: bytes):
        """Append raw incoming bytes to buffer and extract aligned frames."""
        self.buffer.extend(data)
        while len(self.buffer) >= self.frame_size_bytes:
            frame = bytes(self.buffer[:self.frame_size_bytes])
            del self.buffer[:self.frame_size_bytes]
            self.queue.put_nowait(frame)

    async def get_frame(self) -> bytes:
        """Fetch the next aligned audio frame from the queue."""
        return await self.queue.get()
