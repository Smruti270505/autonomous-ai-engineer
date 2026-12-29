"""Compile and run code on a Judge0 server (default: the public https://ce.judge0.com).

Code runs on Judge0's isolated servers, never on this server.
"""
import base64
import os
import re
import time

import httpx
from fastapi import HTTPException

# file extension -> start of the Judge0 language name
LANGUAGES = {
    "c": "C (GCC", "cpp": "C++ (GCC", "cc": "C++ (GCC",
    "py": "Python (3", "java": "Java (", "js": "JavaScript (Node.js",
}
PER_MINUTE = 10
_recent: dict[str, list[float]] = {}
_languages: list[dict] = []


def _limit(user_id: str) -> None:
    now = time.monotonic()
    times = [t for t in _recent.get(user_id, []) if now - t < 60]
    if len(times) >= PER_MINUTE:
        raise HTTPException(429, "Too many runs. Wait a minute.")
    _recent[user_id] = times + [now]


def _request(method: str, path: str, **options):
    base = os.getenv("JUDGE0_URL", "https://ce.judge0.com").rstrip("/")
    key = os.getenv("JUDGE0_KEY")
    headers = {"X-Auth-Token": key} if key else {}
    try:
        response = httpx.request(method, base + path, headers=headers, timeout=60, **options)
    except httpx.HTTPError as error:
        print("Compiler service problem:", type(error).__name__, error, flush=True)
        raise HTTPException(502, "The compiler service is not responding. Try again.")
    if response.status_code == 429:
        raise HTTPException(429, "The free compiler service is busy. Try again later.")
    if response.status_code >= 300:
        print("Compiler service problem:", response.status_code, response.text[:300], flush=True)
        raise HTTPException(502, f"The compiler service returned error {response.status_code}.")
    return response.json()


def _language_id(prefix: str) -> int:
    """Pick the newest version, so no language ID is hard-coded."""
    global _languages
    if not _languages:
        _languages = _request("GET", "/languages")
    matches = [item for item in _languages if item["name"].startswith(prefix)]
    if not matches:
        raise HTTPException(502, "That language is not available right now.")
    return max(matches, key=lambda item: [int(n) for n in re.findall(r"\d+", item["name"])])["id"]


def _encode(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def _decode(text: str | None) -> str:
    return base64.b64decode(text).decode(errors="replace") if text else ""


def run(user_id: str, path: str, code: str, stdin: str) -> dict:
    extension = path.rsplit(".", 1)[-1].lower()
    if extension not in LANGUAGES:
        raise HTTPException(400, "Run works for .c, .cpp, .py, .java and .js files.")
    _limit(user_id)
    data = _request(
        "POST", "/submissions", params={"base64_encoded": "true", "wait": "true"},
        json={"language_id": _language_id(LANGUAGES[extension]),
              "source_code": _encode(code), "stdin": _encode(stdin)},
    )
    status = data.get("status") or {}
    ok = status.get("id") == 3  # "Accepted": compiled and ran without errors
    output = "".join(_decode(data.get(k)) for k in ("compile_output", "stdout", "stderr", "message"))
    if not ok:
        output += f"\n[{status.get('description', 'Did not finish')}]"
    return {"output": output[-20_000:] or "(no output)", "ok": ok}
