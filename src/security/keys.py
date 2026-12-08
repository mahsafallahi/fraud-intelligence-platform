"""Per-user API keys (docs/phase9_design.md §2).

Format: fip_<key_id>_<secret>, key_id = 12 lowercase hex (public), secret = 43 base64url
characters (secrets.token_urlsafe(32), 256 bits). The store keeps only sha256(secret).

Key check (change F): one code path for every outcome. A malformed header is replaced by a
fixed dummy key, an unknown key_id by a dummy record whose hash is random per process, and
hmac.compare_digest runs exactly once for every request, known id or not; only then are
revocation, expiry and the rotation overlap checked. Every failure gives the same 401 to the
caller; the internal reason goes to the log only.

The store file (data/security/api_keys.json, git-ignored) is written only by the CLI
functions below, atomically (temp file + os.replace). KeyStore re-reads it when its
(mtime_ns, size) changes, checked at most once per second, so a revocation takes effect
within 2 s. A store that does not parse at startup stops the process; after startup the
last good copy is kept and `key_store_invalid` is logged.
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from src.security.clock import SystemClock

PREFIX = "fip_"
KEY_RE = re.compile(r"^fip_([0-9a-f]{12})_([A-Za-z0-9_-]{43})$")
KEY_ID_RE = re.compile(r"^[0-9a-f]{12}$")
OWNER_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")    # pseudonyms such as reviewer-1, never an email
SCOPES = ("score", "ask", "model_info")
TIERS = ("public", "analyst")
DEFAULT_DAYS, MAX_DAYS = 90, 365
OVERLAP_SECONDS = 24 * 3600
RELOAD_EVERY = 1.0                                   # seconds between store checks
STORE_VERSION = 1

_DUMMY_KEY_ID = "~malformed~"                       # cannot be a real key_id (not hex)
_DUMMY_SECRET = "A" * 43


class KeyStoreError(RuntimeError):
    """The key store is missing or does not parse."""


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value: str | None) -> float | None:
    if value is None:
        return None
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


# ------------------------------------------------------------------ store file

def _validate_record(r: dict) -> dict:
    if not KEY_ID_RE.match(str(r.get("key_id", ""))):
        raise KeyStoreError("bad key_id")
    if not re.fullmatch(r"[0-9a-f]{64}", str(r.get("secret_sha256", ""))):
        raise KeyStoreError("bad secret_sha256")
    if not OWNER_RE.match(str(r.get("owner", ""))):
        raise KeyStoreError("bad owner")
    if not r.get("scopes") or any(s not in SCOPES for s in r["scopes"]):
        raise KeyStoreError("bad scopes")
    if r.get("tier") not in TIERS:
        raise KeyStoreError("bad tier")
    for field in ("created_at", "expires_at"):
        parse_iso(r[field])
    for field in ("revoked_at", "overlap_until"):
        parse_iso(r.get(field))
    return r


def read_store(path) -> dict[str, dict]:
    """key_id -> record. Raises KeyStoreError (no file contents in the message)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("version") != STORE_VERSION or not isinstance(data.get("keys"), list):
            raise KeyStoreError("unsupported store format")
        records = {}
        for r in data["keys"]:
            _validate_record(r)
            if r["key_id"] in records:
                raise KeyStoreError("duplicate key_id")
            records[r["key_id"]] = r
        return records
    except KeyStoreError:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise KeyStoreError(f"key store unreadable: {type(exc).__name__}") from None


def write_store(path, records: dict[str, dict]) -> None:
    """Atomic: write a temp file in the same folder, then os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps({"version": STORE_VERSION, "keys": list(records.values())}, indent=2) + "\n"
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".api_keys.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(body)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _load_or_empty(path) -> dict[str, dict]:
    return read_store(path) if Path(path).exists() else {}


# ------------------------------------------------------------------ CLI operations

def _new_key_id(existing) -> str:
    while True:
        key_id = secrets.token_hex(6)
        if key_id not in existing:
            return key_id


def create_key(path, owner: str, scopes, tier: str, days: int = DEFAULT_DAYS, clock=None) -> str:
    """Add a key and return the full key string (shown once to the owner, never stored)."""
    clock = clock or SystemClock()
    scopes = list(dict.fromkeys(scopes))
    if not OWNER_RE.match(owner):
        raise ValueError("owner must be a pseudonym such as reviewer-1 (lowercase letters, digits, '-')")
    if not scopes or any(s not in SCOPES for s in scopes):
        raise ValueError(f"scopes must be among {SCOPES}")
    if tier not in TIERS:
        raise ValueError(f"tier must be one of {TIERS}")
    if not 1 <= int(days) <= MAX_DAYS:
        raise ValueError(f"days must be 1..{MAX_DAYS}")
    records = _load_or_empty(path)
    key_id, secret = _new_key_id(records), secrets.token_urlsafe(32)
    now = clock.time()
    records[key_id] = {"key_id": key_id, "secret_sha256": sha256_hex(secret), "owner": owner,
                       "scopes": scopes, "tier": tier, "created_at": iso(now),
                       "expires_at": iso(now + int(days) * 86400), "revoked_at": None,
                       "overlap_until": None, "replaced_by": None}
    write_store(path, records)
    return f"{PREFIX}{key_id}_{secret}"


def revoke_key(path, key_id: str, clock=None) -> None:
    clock = clock or SystemClock()
    records = read_store(path)
    if key_id not in records:
        raise KeyError("unknown key_id")
    if records[key_id]["revoked_at"] is None:
        records[key_id]["revoked_at"] = iso(clock.time())
        write_store(path, records)


def rotate_key(path, key_id: str, days: int = DEFAULT_DAYS, clock=None) -> str:
    """New key with the same owner, scopes and tier; the old one stays valid for 24 h."""
    clock = clock or SystemClock()
    records = read_store(path)
    old = records.get(key_id)
    if old is None or old["revoked_at"] is not None:
        raise KeyError("unknown or revoked key_id")
    new_key = create_key(path, old["owner"], old["scopes"], old["tier"], days, clock)
    records = read_store(path)
    records[key_id]["overlap_until"] = iso(clock.time() + OVERLAP_SECONDS)
    records[key_id]["replaced_by"] = KEY_RE.match(new_key).group(1)
    write_store(path, records)
    return new_key


def finish_rotation(path, key_id: str, clock=None) -> None:
    """End the overlap early: revoke the old key now."""
    if read_store(path)[key_id].get("replaced_by") is None:
        raise KeyError("key was not rotated")
    revoke_key(path, key_id, clock)


def key_state(record: dict, now: float) -> str:
    if record["revoked_at"] is not None:
        return "revoked"
    if now >= parse_iso(record["expires_at"]):
        return "expired"
    if record.get("overlap_until") and now >= parse_iso(record["overlap_until"]):
        return "expired"
    return "active"


def list_keys(path, clock=None) -> list[dict]:
    """Key ids, owners, dates and state; never hashes."""
    clock = clock or SystemClock()
    now = clock.time()
    return [{"key_id": r["key_id"], "owner": r["owner"], "scopes": r["scopes"], "tier": r["tier"],
             "created_at": r["created_at"], "expires_at": r["expires_at"],
             "revoked_at": r["revoked_at"], "overlap_until": r.get("overlap_until"),
             "state": key_state(r, now)} for r in read_store(path).values()]


# ------------------------------------------------------------------ request-time check

@dataclass(frozen=True)
class AuthResult:
    ok: bool
    reason: str                 # "ok" | missing | malformed | unknown | wrong_secret | revoked | expired
    key_id: str | None = None   # set when the header parsed (also for failures)
    tier: str | None = None
    scopes: tuple = ()


class KeyStore:
    """In-memory copy of the store, reloaded on change (checked at most once per second)."""

    def __init__(self, path, clock=None, on_event=None):
        self.path, self.clock = Path(path), clock or SystemClock()
        self.on_event = on_event or (lambda event: None)
        self._lock = threading.Lock()
        self._dummy = {"secret_sha256": secrets.token_hex(32), "revoked_at": None,
                       "expires_at": "1970-01-01T00:00:00Z", "tier": "public", "scopes": []}
        if not self.path.is_file():
            raise KeyStoreError("key store not found")
        self._records = read_store(self.path)            # fail fast at startup
        self._stamp = self._file_stamp()
        self._checked = self.clock.monotonic()

    def _file_stamp(self):
        st = self.path.stat()
        return (st.st_mtime_ns, st.st_size)

    def __len__(self) -> int:
        return len(self._records)

    def maybe_reload(self) -> None:
        with self._lock:
            now = self.clock.monotonic()
            if now - self._checked < RELOAD_EVERY:
                return
            self._checked = now
            try:
                stamp = self._file_stamp()
            except OSError:
                self.on_event({"event": "key_store_invalid"})
                return
            if stamp == self._stamp:
                return
            try:
                self._records = read_store(self.path)
                self._stamp = stamp
                self.on_event({"event": "key_store_reloaded", "key_store_keys": len(self._records)})
            except KeyStoreError:
                self._stamp = stamp                       # do not re-parse the same bad file every second
                self.on_event({"event": "key_store_invalid"})

    def check(self, authorization: str | None) -> AuthResult:
        """The single path of change F: parse, look up, compare (always once), then state."""
        self.maybe_reload()
        reason = None
        scheme, _, token = (authorization or "").partition(" ")
        m = KEY_RE.match(token.strip()) if scheme.lower() == "bearer" else None
        if authorization is None:
            reason = "missing"
        elif m is None:
            reason = "malformed"
        key_id, secret = (m.group(1), m.group(2)) if m else (_DUMMY_KEY_ID, _DUMMY_SECRET)
        record = self._records.get(key_id)
        if record is None:
            record, reason = self._dummy, reason or "unknown"
        same = hmac.compare_digest(sha256_hex(secret), record["secret_sha256"])
        if reason is None and not same:
            reason = "wrong_secret"
        if reason is None:
            state = key_state(record, self.clock.time())
            if state != "active":
                reason = state
        parsed_id = m.group(1) if m else None
        if reason is not None:
            return AuthResult(False, reason, parsed_id)
        return AuthResult(True, "ok", parsed_id, record["tier"], tuple(record["scopes"]))
