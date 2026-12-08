"""Logs without sensitive data (docs/phase9_design.md §6).

Every log line of the security layer goes through log_event(), which keeps only the
allow-listed keys and drops everything else. In strict mode (tests) an unknown key raises,
so a new field cannot slip into the logs unnoticed.

Never logged, in any form: card_key (or its hash), amt, trans_ts, coordinates, client_ref,
question / excerpt / answer text, the API key or its secret or hash, the Authorization
header, bodies, the client address, pydantic input values.
"""

import json
import logging

ALLOWED = frozenset({
    "event", "request_id", "method", "path", "status", "latency_ms", "error", "auth", "key_id",
    "tier", "scope", "rate", "model_version", "alert", "probability_calibrated", "risk_band",
    "answer_status", "refusal_reason", "n_retrieved", "n_cited", "max_cosine", "llm_seconds",
    "truncated", "probe_count", "workers", "snapshot_built_at", "key_store_keys",
})


class ForbiddenLogField(ValueError):
    pass


class EventLogger:
    def __init__(self, name: str, strict: bool = False):
        self.logger = logging.getLogger(name)
        self.strict = strict
        if not self.logger.handlers:          # reuse the app's own handler when it has one
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(message)s"))
            handler._phase9 = True
            self.logger.addHandler(handler)
        self.logger.setLevel(logging.INFO)

    def __call__(self, event: dict) -> None:
        unknown = set(event) - ALLOWED
        if unknown and self.strict:
            raise ForbiddenLogField(f"log field(s) not allow-listed: {sorted(unknown)}")
        clean = {k: v for k, v in event.items() if k in ALLOWED}
        self.logger.info(json.dumps(clean, separators=(",", ":"), default=str))
