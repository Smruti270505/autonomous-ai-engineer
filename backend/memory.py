"""Semantic memory (RAG) using Gemini embeddings, stored as JSON."""
import json
import math

from core import DATA, embed

FILE = DATA / "memory.json"
LIMIT = 200


def _load() -> list[dict]:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def store(text: str) -> None:
    items = _load() + [{"text": text[:4000], "vector": embed(text)}]
    FILE.write_text(json.dumps(items[-LIMIT:]), encoding="utf-8")


def search(query: str, top: int = 3) -> list[str]:
    items = _load()
    if not items:
        return []
    q = embed(query)

    def score(item):
        v = item["vector"]
        norm = math.hypot(*q) * math.hypot(*v)
        return sum(a * b for a, b in zip(q, v)) / norm if norm else 0.0

    return [i["text"] for i in sorted(items, key=score, reverse=True)[:top]]
