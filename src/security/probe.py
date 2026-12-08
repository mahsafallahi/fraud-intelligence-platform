"""Response tiers and the probe-pattern counter of /score (docs/phase9_design.md §4).

- public tier: request_id, model_version, alert, risk_band, reason feature names; no number
  with a gradient, no threshold, no values or contributions.
- analyst tier: the unchanged Phase 6 response.
- risk_band: "alert" if probability_raw >= threshold; "elevated" if probability_raw >= 0.02
  (the Phase 5 trigger threshold); "low" otherwise. Both boundaries are >=.
- ProbeCounter: per key_id, the number of /score requests for the same card in a rolling
  hour; the card is held only as a salted hash (salt random per process, never logged).
  The 21st same-card request within the hour writes one `probe_suspect` line (key_id and
  count only); the request is still served.
"""

import hashlib
import secrets
import threading
from collections import deque

ELEVATED = 0.02
PROBE_WINDOW = 3600.0
PROBE_LIMIT = 20


def risk_band(probability_raw: float, threshold: float) -> str:
    if probability_raw >= threshold:
        return "alert"
    if probability_raw >= ELEVATED:
        return "elevated"
    return "low"


def public_body(request_id: str, model_version: str, alert: bool, band: str, reasons: list) -> dict:
    return {"request_id": request_id, "model_version": model_version, "alert": alert,
            "risk_band": band, "reasons": [r["feature"] for r in reasons]}


class ProbeCounter:
    def __init__(self, now):
        self.now = now                      # callable: seconds (wall clock)
        self._salt = secrets.token_bytes(16)
        self._seen: dict = {}               # (key_id, card hash) -> deque of times
        self._lock = threading.Lock()

    def _card(self, card_key: str) -> str:
        return hashlib.sha256(self._salt + card_key.encode("utf-8")).hexdigest()

    def count(self, key_id: str, card_key: str) -> int:
        """Record one request; return the number of same-card requests in the last hour."""
        with self._lock:
            t = self.now()
            q = self._seen.setdefault((key_id, self._card(card_key)), deque())
            while q and q[0] <= t - PROBE_WINDOW:
                q.popleft()
            q.append(t)
            if len(self._seen) > 100_000:   # bound memory: drop idle entries
                for k in [k for k, v in self._seen.items() if not v or v[-1] <= t - PROBE_WINDOW]:
                    del self._seen[k]
            return len(q)
