"""All settings in one place, read from environment variables."""
import os

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://faultfinder:dev-only@localhost:5433/faultfinder")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6380/0")

STREAM, GROUP = "logs", "writers"
MAX_QUEUED_BATCHES = int(os.getenv("MAX_QUEUED_BATCHES", "20000"))

WINDOW_SECONDS = 60     # each check looks at the last minute
CHECK_EVERY = 5         # seconds between checks
MIN_REQUESTS = 20       # fewer than this is too little to judge
MAX_ERROR_RATE = 0.05   # 5% server errors
MAX_P95_MS = 500.0      # 95% of requests should be faster than this
CLOSE_AT = 0.5          # an incident closes only below half the limit, so it can't flicker open and shut

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

SHOP_URL = os.getenv("SHOP_URL", "")    # empty switches the "Break it" drills off


def ingest_keys() -> dict[str, str]:
    """INGEST_KEYS="shop:key1,billing:key2" -> {"shop": "key1", "billing": "key2"}"""
    pairs = (p.split(":", 1) for p in os.getenv("INGEST_KEYS", "").split(",") if ":" in p)
    return {name.strip(): key.strip() for name, key in pairs if key.strip()}
