"""Compile and run code on Wandbox (https://wandbox.org).

Code runs on Wandbox's isolated servers, never on this server.
"""
import re
import time

import httpx
from fastapi import HTTPException

API = "https://wandbox.org/api"
# file extension -> (Wandbox language, prefix of the compiler names to use)
LANGUAGES = {
    "c": ("C", "gcc-"), "cpp": ("C++", "gcc-"), "cc": ("C++", "gcc-"),
    "py": ("Python", "cpython-"), "java": ("Java", "openjdk-"), "js": ("JavaScript", "nodejs-"),
}
PER_MINUTE = 10
_recent: dict[str, list[float]] = {}
_compilers: list[dict] = []


def _limit(user_id: str) -> None:
    now = time.monotonic()
    times = [t for t in _recent.get(user_id, []) if now - t < 60]
    if len(times) >= PER_MINUTE:
        raise HTTPException(429, "Too many runs. Wait a minute.")
    _recent[user_id] = times + [now]


def _request(method: str, url: str, **options):
    try:
        response = httpx.request(method, url, timeout=60, **options)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as error:
        print("Compiler service problem:", type(error).__name__, error, flush=True)
        raise HTTPException(502, "The compiler service is not responding. Try again.")


def _compiler(language: str, prefix: str) -> str:
    """Pick the newest released compiler, so no version number is hard-coded."""
    global _compilers
    if not _compilers:
        _compilers = _request("GET", f"{API}/list.json")
    names = [c["name"] for c in _compilers
             if c["language"] == language and c["name"].startswith(prefix) and "head" not in c["name"]]
    if not names:
        raise HTTPException(502, f"No {language} compiler is available right now.")
    return max(names, key=lambda n: [int(x) for x in re.findall(r"\d+", n)])


def run(user_id: str, path: str, code: str, stdin: str) -> dict:
    extension = path.rsplit(".", 1)[-1].lower()
    if extension not in LANGUAGES:
        raise HTTPException(400, "Run works for .c, .cpp, .py, .java and .js files.")
    _limit(user_id)
    if extension == "java":
        # Wandbox names the file prog.java, so a public class would not compile.
        code = re.sub(r"\bpublic\s+((final\s+)?class)\b", r"\1", code)
    body = {"compiler": _compiler(*LANGUAGES[extension]), "code": code, "stdin": stdin}
    data = _request("POST", f"{API}/compile.json", json=body)

    output = "".join(data.get(k) or "" for k in ("compiler_error", "program_output", "program_error"))
    if data.get("signal"):
        output += f"\nStopped: {data['signal']} (the program may have run too long)"
    return {"output": output[-20_000:] or "(no output)", "ok": str(data.get("status")) == "0"}
