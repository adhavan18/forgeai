"""prints how much of the groq free tier is left for each model forgeai uses (one tiny request per model)."""
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
key = os.getenv("GROQ_API_KEY")
if not key:
    raise SystemExit("no GROQ_API_KEY in .env")
for m in ["openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"]:
    r = httpx.post("https://api.groq.com/openai/v1/chat/completions", timeout=60,
                   headers={"Authorization": f"Bearer {key}"},
                   json={"model": m, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 5})
    h = r.headers
    print(f"{m:24s} {r.status_code}  requests left today {h.get('x-ratelimit-remaining-requests')}/{h.get('x-ratelimit-limit-requests')}"
          f"  tokens this minute {h.get('x-ratelimit-remaining-tokens')}/{h.get('x-ratelimit-limit-tokens')}")
