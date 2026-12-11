"""Settings, read from the environment (and `.env`) once at import."""

import os

from dotenv import load_dotenv

load_dotenv()

APP_VERSION = "0.6.9-v9.10.2-guideline-chunks"

# Shared with the web app; every route except the liveness probes requires it
# (DEF-029). Unset or short means the service refuses to start.
AI_SERVICE_TOKEN = os.getenv("AI_SERVICE_TOKEN") or None
MIN_TOKEN_LENGTH = 32

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
DEFAULT_LLM_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:32b")
EMBEDDING_MODEL_NAME = os.getenv("EMBEDDING_MODEL", "BAAI/bge-m3")
# Unset lets FlagEmbedding choose: CUDA, then Apple MPS, then CPU. Docker on
# macOS sees no GPU, which is why the Mac demo runs this service natively (LIM-008).
EMBEDDING_DEVICE = os.getenv("EMBEDDING_DEVICE") or None
QDRANT_URL = os.getenv("QDRANT_URL", "http://127.0.0.1:6333")
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY") or None

VECTOR_SIZE = 1024

# Per-rule targeted student evidence is repeated once per semantic rule, so this
# cap bounds the prompt as the rule set grows.
SECTION_EVIDENCE_CHARS = int(os.getenv("SEMANTIC_SECTION_CHARS", "3000"))
# Semantic rules are validated in batches. One prompt carrying every rule
# overflows both the context window and the output budget, and Ollama truncates
# silently, which turns every rule into NOT VERIFIED.
SEMANTIC_BATCH_SIZE = int(os.getenv("SEMANTIC_BATCH_SIZE", "12"))
SEMANTIC_CONTEXT_CHUNKS = int(os.getenv("SEMANTIC_CONTEXT_CHUNKS", "12"))
SEMANTIC_STUDENT_CHARS = int(os.getenv("SEMANTIC_STUDENT_CHARS", "14000"))
# Rough chars-per-token used only to warn before Ollama silently truncates a
# prompt that exceeds num_ctx.
CHARS_PER_TOKEN = 3.5
# One Ollama call now covers a whole batch of semantic rules, so it runs far
# longer than the single-shot calls the old 300 s cap was sized for. A batch
# that overruns surfaces as an empty-message 503 and loses the whole job.
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "900"))
# How long the model may read a guideline, when the caller sets no budget. Pieces
# it has not reached by then fall back to the text parser's rules.
GUIDELINE_PARSE_SECONDS = float(os.getenv("GUIDELINE_PARSE_SECONDS", "1500"))
