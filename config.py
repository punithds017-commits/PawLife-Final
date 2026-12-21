"""AI settings, read from environment variables (never hard-code secrets)."""
import os

try:  # optional: load a local .env file
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), encoding="utf-8-sig")
except ImportError:
    pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
if GEMINI_API_KEY == "your_api_key_here":
    GEMINI_API_KEY = ""
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip()


def _int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _float(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


SECRET_KEY = os.environ.get("SECRET_KEY", "change-me-in-production")

# --- Chat (hosted LLM, called only from the Flask backend) -----------------
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "anthropic").lower()  # anthropic | openai
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "")  # required; check your provider's current model list
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1")  # openai-compatible only
LLM_TIMEOUT = _int("LLM_TIMEOUT", 25)
CHAT_MAX_CHARS = _int("CHAT_MAX_CHARS", 1000)
CHAT_HISTORY_TURNS = _int("CHAT_HISTORY_TURNS", 6)
CHAT_RATE_PER_MIN = _int("CHAT_RATE_PER_MIN", 15)

# --- Local LLM (Flan-T5-small, runs fully on CPU, no API key needed) --------
# Run  training/setup_llm.bat  once to download the ~300 MB model.
# Optionally run  training/finetune_local_llm.py  to fine-tune on pet-care data.
LOCAL_LLM_ENABLED = os.environ.get("LOCAL_LLM_ENABLED", "1") == "1"

# --- Image screening ---------------------------------------------------------
IMAGE_INFERENCE_URL = os.environ.get("IMAGE_INFERENCE_URL", "")
IMAGE_INFERENCE_KEY = os.environ.get("IMAGE_INFERENCE_KEY", "")
IMAGE_TIMEOUT = _int("IMAGE_TIMEOUT", 20)
MAX_IMAGE_MB = _int("MAX_IMAGE_MB", 8)
MAX_IMAGE_PIXELS = _int("MAX_IMAGE_PIXELS", 25_000_000)
MIN_IMAGE_SIDE = _int("MIN_IMAGE_SIDE", 224)
# Placeholder abstention threshold: tune on the VALIDATION set, then record it in the report.
IMAGE_MIN_SCORE = _float("IMAGE_MIN_SCORE", 0.60)
IMAGE_RATE_PER_MIN = _int("IMAGE_RATE_PER_MIN", 6)
# Blur quality gate: edge-variance threshold below which a photo is flagged as too blurry.
# Typical real-world values: sharp photo ~2000+, slightly soft ~500-2000, very blurry <300.
IMAGE_BLUR_THRESHOLD = _int("IMAGE_BLUR_THRESHOLD", 300)
# Images are processed in memory and discarded unless retention is explicitly switched on.
STORE_IMAGES = os.environ.get("STORE_IMAGES", "0") == "1"
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
