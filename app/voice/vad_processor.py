# erp_ai/app/voice/vad_processor.py
"""
Silero VAD (Voice Activity Detection) ONNX Processor.
Runs real-time speech detection on incoming audio frames.
Downloads the model dynamically from a stable Github repository if not present.
"""

import os
import urllib.request
import numpy as np
import onnxruntime as ort

class SileroVADProcessor:
    def __init__(self, model_path: str = None, threshold: float = 0.6):
        if model_path is None:
            dir_path = os.path.dirname(os.path.abspath(__file__))
            model_path = os.path.join(dir_path, "silero_vad.onnx")
        
        self.model_path = model_path
        self.threshold = threshold
        self.session = None
        self.reset_states()

    def _ensure_model_exists(self):
        """Downloads the ONNX model from k2-fsa stable release if not already cached."""
        if not os.path.exists(self.model_path):
            print(f"Downloading Silero VAD ONNX model to {self.model_path}...")
            url = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx"
            os.makedirs(os.path.dirname(self.model_path), exist_ok=True)
            try:
                urllib.request.urlretrieve(url, self.model_path)
                print("Download completed successfully.")
            except Exception as e:
                print(f"Failed to download Silero VAD model: {e}")
                raise e

    def init_session(self):
        """Initializes the ONNX runtime inference session."""
        if self.session is None:
            self._ensure_model_exists()
            opts = ort.SessionOptions()
            opts.log_severity_level = 3  # Suppress warnings
            self.session = ort.InferenceSession(
                self.model_path, 
                opts, 
                providers=["CPUExecutionProvider"]
            )

    def reset_states(self):
        """Resets recurrent state h & c tensors to zero for a new audio stream session."""
        self._h = np.zeros((2, 1, 64), dtype=np.float32)
        self._c = np.zeros((2, 1, 64), dtype=np.float32)

    def process_frame(self, frame: bytes) -> float:
        """Process a 512-sample (32ms at 16kHz) 16-bit mono PCM frame and return speech probability."""
        self.init_session()
        
        # Convert raw bytes (16-bit PCM) to float32 normalized numpy array
        audio_data = np.frombuffer(frame, dtype=np.int16).astype(np.float32) / 32768.0
        
        # Ensure correct shape (1, 512)
        if len(audio_data) < 512:
            pad = 512 - len(audio_data)
            audio_data = np.pad(audio_data, (0, pad), 'constant')
        elif len(audio_data) > 512:
            audio_data = audio_data[:512]
            
        input_tensor = np.expand_dims(audio_data, axis=0)  # Shape (1, 512)
        
        inputs = {
            "x": input_tensor,
            "h": self._h,
            "c": self._c
        }
        
        # Run inference using the Silero VAD ONNX model inputs and outputs
        prob_out, hn, cn = self.session.run(["prob", "new_h", "new_c"], inputs)
        
        # Save recurrent state for the next step
        self._h = hn
        self._c = cn
        
        return float(prob_out[0, 0])

    def is_speech(self, frame: bytes) -> bool:
        """Determines if the frame contains speech based on the threshold."""
        prob = self.process_frame(frame)
        return prob >= self.threshold
