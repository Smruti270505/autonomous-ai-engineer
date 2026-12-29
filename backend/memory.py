"""Per-user memory. Semantic search with Gemini embeddings when available, else by words."""
import math
import os
import re

from core import embed


def _vector(text: str):
    if not os.getenv("GEMINI_API_KEY"):
        return None
    try:
        return embed(text)
    except Exception as error:
        print("Embedding unavailable:", error, flush=True)
        return None


def store(user, text: str) -> None:
    user.add_memory(text, _vector(text))


def search(user, query: str, top: int = 3) -> list[str]:
    items = user.memories()
    if not items:
        return []
    q = _vector(query)
    words = set(re.findall(r"\w+", query.lower()))

    def score(item):
        v = item.get("vector")
        if q and v:
            norm = math.hypot(*q) * math.hypot(*v)
            return sum(a * b for a, b in zip(q, v)) / norm if norm else 0.0
        return len(words & set(re.findall(r"\w+", item["text"].lower()))) / (len(words) or 1)

    ranked = sorted(items, key=score, reverse=True)[:top]
    return [i["text"] for i in ranked if score(i) > 0]
