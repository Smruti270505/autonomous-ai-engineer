"""Shared settings, safe file paths and the Gemini calls."""
import json
import os
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import HTTPException

load_dotenv()

BASE = Path(__file__).parent
WORKSPACE = Path(os.getenv("WORKSPACE_DIR") or BASE / "workspace").resolve()
DATA = Path(os.getenv("DATA_DIR") or BASE / "data").resolve()
WORKSPACE.mkdir(parents=True, exist_ok=True)
DATA.mkdir(parents=True, exist_ok=True)
MAX_CHARS = 200_000
SKIP_DIRS = {"node_modules", "__pycache__", "venv"}


def safe_path(relative: str) -> Path:
    """Resolve a user-supplied path and refuse anything outside the workspace."""
    try:
        target = (WORKSPACE / relative).resolve()
        parts = target.relative_to(WORKSPACE).parts
    except (ValueError, OSError):
        raise HTTPException(400, "Invalid path.")
    if not parts or any(p.startswith(".") for p in parts):
        raise HTTPException(400, "Invalid path.")
    return target


def workspace_files() -> list[str]:
    found = []
    for root, dirs, names in os.walk(WORKSPACE):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS]
        for name in names:
            path = Path(root) / name
            if not name.startswith(".") and not path.is_symlink():
                found.append(path.relative_to(WORKSPACE).as_posix())
    return sorted(found)


def read_text(target: Path) -> str:
    if not target.is_file():
        raise HTTPException(404, "File not found.")
    if target.stat().st_size > MAX_CHARS:
        raise HTTPException(413, "File is too large.")
    try:
        return target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise HTTPException(415, "Not a text file.")


def _post(model: str, method: str, body: dict) -> dict:
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise HTTPException(503, "Server is missing GEMINI_API_KEY.")
    for attempt in range(1, 4):
        try:
            response = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:{method}",
                headers={"x-goog-api-key": key},
                json=body,
                timeout=httpx.Timeout(180, connect=20),
            )
            break
        except httpx.HTTPError as error:
            print(f"Gemini connection problem (try {attempt}): {type(error).__name__}: {error}", flush=True)
            # A slow answer is not retried: it would only keep the user waiting longer.
            if attempt == 3 or isinstance(error, httpx.ReadTimeout):
                raise HTTPException(502, f"Could not reach Gemini ({type(error).__name__}). Try again.")
            time.sleep(2)
    if response.status_code == 429:
        raise HTTPException(429, "Gemini free limit reached. Wait and try again.")
    if response.status_code != 200:
        print("Gemini error", response.status_code, response.text[:500])
        raise HTTPException(502, f"Gemini returned error {response.status_code}. Check the server logs.")
    return response.json()


def generate(contents, system: str = "", schema: dict | None = None):
    """Ask Gemini. Returns text, or a parsed object when a schema is given."""
    if isinstance(contents, str):
        contents = [{"role": "user", "parts": [{"text": contents}]}]
    body: dict = {"contents": contents}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if schema:
        body["generationConfig"] = {"responseMimeType": "application/json", "responseSchema": schema}
    data = _post(os.getenv("GEMINI_MODEL", "gemini-3.8-flash"), "generateContent", body)
    try:
        candidate = data["candidates"][0]
        if candidate.get("finishReason") == "MAX_TOKENS":
            raise HTTPException(502, "The answer was cut off. Ask for a smaller change.")
        text = "".join(p.get("text", "") for p in candidate["content"]["parts"] if not p.get("thought"))
        return json.loads(text) if schema else text
    except (KeyError, IndexError, TypeError, ValueError):
        raise HTTPException(502, "Gemini sent an unreadable answer. Try again.")


def embed(text: str) -> list[float]:
    model = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
    data = _post(model, "embedContent", {"model": f"models/{model}", "content": {"parts": [{"text": text[:6000]}]}})
    return data["embedding"]["values"]
