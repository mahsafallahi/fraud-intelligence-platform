"""Opaque transaction references for the MCP server (Phase 9, docs/phase9_design.md §8, change H).

A txn_ref is "R" + 10 random lowercase hex characters (secrets.token_hex(5)). It carries no
information: it is not derived from the card, the transaction, the time or the amount. The
map (data/mcp/txn_refs.json, git-ignored) resolves a ref to one complete scoring request,
so the client LLM sees only the ref, never the card token. Built by scripts/build_mcp_refs.py
with a fresh draw every time (old refs stop working); read once at server startup.
"""

import hashlib
import json
import os
import re
import secrets
import tempfile
from pathlib import Path

REF_RE = re.compile(r"^R[0-9a-f]{10}$")
REQUEST_FIELDS = ("card_key", "trans_ts", "amt", "category", "merch_lat", "merch_long")
MAP_VERSION = 1
MAX_LIST = 20


class RefMapError(RuntimeError):
    pass


def build_map(rows) -> dict:
    """rows: dicts with REQUEST_FIELDS and "day" (YYYY-MM-DD). Returns the map with random refs."""
    refs = {}
    for row in rows:
        ref = "R" + secrets.token_hex(5)
        while ref in refs:
            ref = "R" + secrets.token_hex(5)
        refs[ref] = {**{k: row[k] for k in REQUEST_FIELDS}, "day": row["day"]}
    return {"version": MAP_VERSION, "refs": refs}


def write_map(path, data: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".txn_refs.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class AlertRefs:
    def __init__(self, data: dict, sha256: str = ""):
        if data.get("version") != MAP_VERSION or not isinstance(data.get("refs"), dict):
            raise RefMapError("unsupported ref map format")
        if not all(REF_RE.match(r) for r in data["refs"]):
            raise RefMapError("malformed ref in the map")
        self.refs, self.sha256 = data["refs"], sha256

    @classmethod
    def load(cls, path) -> "AlertRefs":
        raw = Path(path).read_bytes()
        return cls(json.loads(raw), hashlib.sha256(raw).hexdigest())

    def __len__(self) -> int:
        return len(self.refs)

    def request(self, ref) -> dict | None:
        """The scoring request of a ref, or None for an unknown or malformed ref."""
        if not isinstance(ref, str) or not REF_RE.match(ref):
            return None
        row = self.refs.get(ref)
        return None if row is None else {k: row[k] for k in REQUEST_FIELDS}

    def listing(self, day: str | None = None, limit: int = MAX_LIST) -> list[dict]:
        """Refs with their alert day and category only (both non-identifying)."""
        out = [{"txn_ref": ref, "day": row["day"], "category": row["category"]}
               for ref, row in sorted(self.refs.items(), key=lambda kv: (kv[1]["day"], kv[0]))
               if day is None or row["day"] == day]
        return out[:limit]
