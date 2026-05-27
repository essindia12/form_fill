# ERP Voice Assistant: System Architecture & Production Playbook

This document details the technologies, data flow, architecture, and production deployment strategies for the real-time Voice-Controlled ERP Agent.

---

## 1. System Architecture

The system utilizes a hybrid local-and-cloud architecture. Low-latency, client-facing audio capturing is handled in the browser, voice activity segmentation runs locally on the server via ONNX runtime, and the agentic state machine runs via LangGraph utilizing Gemini 2.5 Flash.

```mermaid
graph TD
    User([User Browser]) <-->|WSS / JSON & Binary PCM| WebWS[FastAPI WebSocket /chat/voice]
    WebWS <-->|Audio Buffers| VAD[Silero VAD v5 ONNX]
    WebWS -->|Segment Slice| STT[STT Microservice Whisper]
    WebWS <-->|State Updates| Graph[LangGraph Orchestrator]
    Graph <-->|MCP Client| MCP[FastMCP Database Server]
    MCP <-->|SQLAlchemy ORM| DB[(SQLite/PostgreSQL DB)]
    Graph -->|Text Response| TTS[TTS Microservice Kokoro-82M]
    TTS -->|PCM Audio Stream| WebWS
```

---

## 2. Technology Stack & Operational Mechanisms

### A. Real-Time WebSockets (FastAPI)
* **Path**: [`app/routes/voice.py`](file:///d:/screen_reader/erp_ai/app/routes/voice.py)
* **Mechanism**: Establishes a persistent, bi-directional connection. The browser streams raw **16kHz 16-bit Mono Linear PCM** binary chunks to the server, and the server streams back JSON logging frames, text tokens, and binary TTS audio chunks.

### B. Voice Activity Detection (VAD)
* **Model**: **Silero VAD (v5) ONNX**
* **Path**: [`app/voice/vad_processor.py`](file:///d:/screen_reader/erp_ai/app/voice/vad_processor.py)
* **Mechanism**: Runs inside a dedicated class wrapping ONNX Runtime. It processes incoming audio in windows of `512` samples. It maintains state variables (`x`, `h`, `c`) across frames.
* **Silence Threshold**: A probability threshold of `0.6` distinguishes active speech from background ambient noise. Silence detected for more than `0.8s` (after speech) triggers a segment slice for transcription.

### C. Speech-to-Text (STT)
* **Technologies**: Server-Side Whisper (or Faster-Whisper) & Web Speech API (`webkitSpeechRecognition`) fallback.
* **Mechanism**:
  * **Primary (Server-side)**: When silence is triggered, the accumulated PCM audio buffer is converted into a WAV file in memory and sent to `http://localhost:8003/transcribe` returning a JSON string.
  * **Secondary (Client-side Fallback)**: Runs speech-to-text locally inside the browser sandbox. If the server-side STT container is offline, it sends raw text transcripts over the socket via the `browser_transcript` event.

### D. Text-to-Speech (TTS)
* **Model**: **Kokoro-82M** (Single-file 82 million parameter neural generator running over HTTP on port `8002`).
* **Client Fallback**: Web Speech Synthesis (`SpeechSynthesisUtterance`).
* **Mechanism**: Streams chunked raw float audio back to the client. The client queues and plays chunks in order using the Web Audio API (`AudioContext.createBufferSource`).

### E. Agentic State Machine (LangGraph)
* **Path**: [`agents/graph.py`](file:///d:/screen_reader/erp_ai/agents/graph.py)
* **Graph Topology**:
  `intent_node` -> `extraction_node` -> `validation_node` -> (conditional routing) -> `followup_node` / `confirmation_node` / `execution_node` / `general_node`.
* **State Persistence**: State updates are accumulated during the event stream (`flat_state`) and persisted as a serialized JSON string in the `ConversationSession` database table.

---

## 3. Advanced Conversational Capabilities

### A. User Barge-in (Interruption Handling)
If the user interrupts the assistant while it is speaking:
1. The VAD detects user speech or the client-side Speech Recognition captures input.
2. The client stops the speaker/Web Audio playback immediately and sends an `interrupt` WebSocket signal.
3. The server intercepts the signal, calls `.cancel()` on the running asyncio LangGraph/TTS tasks, clears output buffers, and logs the interruption.

### B. Fuzzy Search & Typo Matching
To prevent the agent from looping on missing details due to transcription spelling variations:
* **Items**: If a search (e.g. for `"laptops"`) returns empty, the tool automatically tries singularized variations (`"laptop"`) and splits query words to perform overlap-containment checks.
* **Customers**: Performs phonetic prefix matching (e.g., matching `"pre enterprise"` or `"Priya Enterprise"` to `"Priya Enterprises"`) by comparing matching character prefixes.

---

## 4. Production Deployment Playbook

Moving a real-time voice system to production requires transitioning from localhost environments to secured, scalable, and high-performance infrastructures.

### A. Network & SSL/TLS Requirements (Microphone Access)
> [!IMPORTANT]
> **WebRTC & Microphone Sandbox Restrictions**:
> Browsers strictly block microphone access (`navigator.mediaDevices.getUserMedia`) on non-secure origins. In production, **HTTPS and WSS (WebSocket Secure) are mandatory**.
* **Configuration**:
  * Set up a Reverse Proxy (such as **Nginx** or **Caddy**) with Let's Encrypt SSL certificates.
  * Configure Nginx to support WebSocket upgrading:
    ```nginx
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    ```

### B. Database Migration (SQLite to PostgreSQL)
While SQLite is excellent for development and local testing, it does not support high-concurrency write operations due to file locking.
* **Action**: Update the `DATABASE_URL` environment variable to point to a managed PostgreSQL cluster (e.g. AWS RDS or Supabase).
* **Driver**: Replace `sqlite+aiosqlite` with `postgresql+asyncpg` in `requirements.txt`.
* **Pooling**: Ensure `async_engine` sets appropriate pool limits (`pool_size=20`, `max_overflow=10`).

### C. GPU Acceleration for AI Microservices
Generating TTS audio via Kokoro-82M and transcribing audio via Whisper is highly compute-intensive. Running these on CPU leads to high latency.
* **Action**: Host the STT and TTS services on GPU-enabled instances (e.g. AWS EC2 `g4dn.xlarge` or RunPod).
* **Dependencies**: Configure NVIDIA Container Toolkit to pass GPU cores to Docker Compose:
  ```yaml
  deploy:
    resources:
      reservations:
        devices:
          - driver: nvidia
            count: all
            capabilities: [gpu]
  ```

### D. WebSocket Load Balancing
WebSockets maintain a persistent state. Standard round-robin load balancing will break sessions.
* **Action**: Configure your load balancer (such as Nginx or AWS ALB) to use **Sticky Sessions (IP Hash or Cookie-based persistence)**.
* **Distributed Session Store**: If scaling horizontally across multiple FastAPI servers, store conversation states in a distributed **Redis** database cache instead of PostgreSQL/SQLite.

### E. Rate Limiting and Cost Control
* **Context**: LLM calls and TTS generation generate API and compute costs.
* **Action**: Implement token bucket rate limiting on the `/chat/voice` endpoint. Close WebSocket connections exceeding 10 consecutive minutes or 50 queries per session to prevent run-away background connections.
