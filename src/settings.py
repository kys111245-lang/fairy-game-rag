from __future__ import annotations

import os
import tomllib
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
DB_DIR = ROOT / "chroma_db"
load_dotenv(ROOT / ".env")

with (ROOT / "config.toml").open("rb") as _f:
    CONFIG = tomllib.load(_f)

GMS_KEY = os.getenv("GMS_KEY", "").strip()
GMS_BASE_URL = os.getenv("GMS_BASE_URL", "https://gms.ssafy.io/gmsapi/api.openai.com/v1/")
CHAT_MODEL = os.getenv("GMS_MODEL", CONFIG["models"]["chat_model"])
EMBEDDING_MODEL = os.getenv("GMS_EMBEDDING_MODEL", CONFIG["models"]["embedding_model"])
WIKI_CONTACT = os.getenv("WIKI_CONTACT", "").strip()
