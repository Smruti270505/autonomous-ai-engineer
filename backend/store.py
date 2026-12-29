"""One user's data in Supabase.

Every request is made with that user's own login token, so Row Level Security
(see supabase/schema.sql) stops anyone from reaching another user's rows.
"""
import os
import posixpath

import httpx
from fastapi import Header, HTTPException


def clean_path(path: str) -> str:
    path = path.strip()
    parts = path.split("/")
    if not path or len(path) > 300 or "\\" in path or "\0" in path or posixpath.isabs(path) \
            or any(p == "" or p.startswith(".") for p in parts):
        raise HTTPException(400, "Invalid path.")
    return path


def _config() -> tuple[str, str]:
    url, key = os.getenv("SUPABASE_URL", "").rstrip("/"), os.getenv("SUPABASE_KEY", "")
    if not url or not key:
        raise HTTPException(503, "Server is missing SUPABASE_URL or SUPABASE_KEY.")
    return url, key


def _send(method: str, url: str, **options) -> httpx.Response:
    try:
        return httpx.request(method, url, timeout=20, **options)
    except httpx.HTTPError:
        raise HTTPException(502, "Could not reach the database. Try again.")


class Store:
    def __init__(self, token: str):
        self.url, key = _config()
        self.headers = {"apikey": key, "Authorization": f"Bearer {token}"}

    def _call(self, method: str, table: str, params=None, body=None, prefer=None):
        headers = dict(self.headers, **({"Prefer": prefer} if prefer else {}))
        response = _send(method, f"{self.url}/rest/v1/{table}", params=params, json=body, headers=headers)
        if response.status_code >= 300:
            print("Database error", response.status_code, response.text[:300], flush=True)
            if "File limit" in response.text:
                raise HTTPException(400, "File limit reached (100).")
            raise HTTPException(400 if response.status_code < 500 else 502, "The database rejected that request.")
        return response.json() if response.content else None

    # Files
    def files(self) -> list[str]:
        return sorted(r["path"] for r in self._call("GET", "files", {"select": "path"}))

    def all_files(self) -> list[tuple[str, str]]:
        rows = self._call("GET", "files", {"select": "path,content"})
        return sorted((r["path"], r["content"]) for r in rows)

    def find(self, path: str, table: str = "files") -> str | None:
        rows = self._call("GET", table, {"select": "content", "path": f"eq.{clean_path(path)}"})
        return rows[0]["content"] if rows else None

    def read(self, path: str) -> str:
        content = self.find(path)
        if content is None:
            raise HTTPException(404, "File not found.")
        return content

    def write(self, path: str, content: str, table: str = "files") -> None:
        self._call("POST", table, {"on_conflict": "user_id,path"},
                   {"path": clean_path(path), "content": content},
                   "resolution=merge-duplicates,return=minimal")

    def delete(self, path: str) -> None:
        self._call("DELETE", "files", {"path": f"eq.{clean_path(path)}"})

    def rename(self, old: str, new: str) -> None:
        self._call("PATCH", "files", {"path": f"eq.{clean_path(old)}"}, {"path": clean_path(new)})

    def backup(self, path: str) -> None:
        self.write(path, self.read(path), "backups")

    # History, memory and limits
    def log(self, entry: str) -> None:
        self._call("POST", "history", body={"entry": entry[:300]}, prefer="return=minimal")

    def history(self) -> list[str]:
        rows = self._call("GET", "history", {"select": "entry", "order": "id.desc", "limit": "40"})
        return [r["entry"] for r in reversed(rows)]

    def add_memory(self, text: str, vector) -> None:
        self._call("POST", "memory", body={"text": text[:4000], "vector": vector}, prefer="return=minimal")

    def memories(self) -> list[dict]:
        return self._call("GET", "memory", {"select": "text,vector", "order": "id.desc", "limit": "200"})

    def charge(self, cost: int = 1) -> None:
        if not self._call("POST", "rpc/use_ai_quota", body={"cost": cost}):
            raise HTTPException(429, "Daily AI limit reached. Try again tomorrow.")


def current_user(authorization: str = Header(default="")) -> Store:
    """FastAPI dependency: check the login token and return that user's store."""
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "Please log in.")
    store = Store(token)
    response = _send("GET", f"{store.url}/auth/v1/user", headers=store.headers)
    if response.status_code != 200:
        raise HTTPException(401, "Your login expired. Log in again.")
    store.user_id = response.json()["id"]
    return store
