import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "").strip()


def validate_database_config() -> None:
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is missing from the root .env file")


def validate_llm_config() -> None:
    missing = [name for name, value in (("LLM_API_KEY", LLM_API_KEY), ("LLM_BASE_URL", LLM_BASE_URL), ("LLM_MODEL", LLM_MODEL)) if not value]
    if missing:
        raise RuntimeError(f"Missing LLM configuration in root .env: {', '.join(missing)}")
