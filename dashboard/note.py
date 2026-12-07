"""The Phase 7 analyst note for one fraud alert: live when the local Ollama server runs,
otherwise the pre-generated note when one exists for that alert.

Live: the deterministic baseline of Phase 7 (src/agent/workflow.run_baseline), unchanged:
the alert is scored in process by the model that raised it (the Phase 6 scorer over the
serving snapshot, as the MCP server does), the frozen retrieval (src/rag/config.py)
searches the pinned index, and the pre-registered chat model writes the cited text. The
LLM never sees card_key, coordinates or the age_band / urban values (D4, D5), and the
rendered note does not show the card token.

Pre-generated: dashboard/notes/pregenerated.json, written by scripts/pregenerate_notes.py
for the first champion fraud alert of each replay week (primary run, weeks counted from
2020-10-01), with the model, index hash, date and week of each note.
"""

import json
import socket
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
F_BUNDLE = PROJECT_ROOT / "models" / "F"
REPLAY_BUNDLES = PROJECT_ROOT / "data" / "replay" / "primary-batch" / "bundles"
RAG_PREREG = PROJECT_ROOT / "data" / "rag" / "eval" / "preregistration.json"
PREGENERATED = Path(__file__).resolve().parent / "notes" / "pregenerated.json"

REQUEST_SQL = """
    select f.card_key, f.trans_ts, f.amt, m.category, f.merch_lat, f.merch_long
    from fact_transactions f join dim_merchant m using (merchant_key)
    where f.trans_num = ?
"""


def ollama_up(host: str = "127.0.0.1", port: int = 11434, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


# ---------------------------------------------------------------- pre-generated notes
@lru_cache(maxsize=4)
def _load(path: str, mtime: float) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def pregenerated(path: Path | None = None) -> dict | None:
    """The committed pre-generated notes (fingerprint + notes), or None when the file is absent."""
    path = path or PREGENERATED
    if not path.is_file():
        return None
    return _load(str(path), path.stat().st_mtime)


def pregenerated_for(alert_id: str, path: Path | None = None) -> tuple[dict, dict] | None:
    """(note, fingerprint) for an alert id (first 8 characters of trans_num), or None."""
    p = pregenerated(path)
    if p is None:
        return None
    note = next((n for n in p["notes"] if n["alert_id"] == alert_id[:8]), None)
    return (note, p["fingerprint"]) if note else None


# ---------------------------------------------------------------- live generation
def bundle_dir(bundle_id: str) -> Path:
    from src.api.bundle import load_bundle
    f = load_bundle(F_BUNDLE)
    return F_BUNDLE if f.bundle_id.startswith(bundle_id) else next(REPLAY_BUNDLES.glob(f"{bundle_id}*"))


class InProcessScore:
    """Phase 7's score tool, with the Phase 6 scorer in process instead of HTTP.

    `last_response` keeps the scorer's response for the mechanical checks; only the
    LLMAlertContext view (no card token, no coordinates) goes towards the LLM.
    """

    def __init__(self, request: dict, bundle):
        self.request, self.bundle = request, bundle
        self.last_response = None

    def __call__(self, txn_ref: str):
        from src.agent.context import llm_context
        from src.agent.tools import ScoreResult
        from src.api.history import SnapshotStore
        from src.api.scoring import score_transaction
        from src.replay.data import SERVING_DB
        store = SnapshotStore(SERVING_DB)
        try:
            s = score_transaction(self.bundle, store, **self.request)
        finally:
            store.close()
        response = {"model_version": self.bundle.model_version, "raw_score": s.raw_score,
                    "probability_raw": s.probability_raw, "probability_calibrated": s.probability_calibrated,
                    "alert": s.alert, "threshold": self.bundle.threshold, "reasons": s.reasons}
        self.last_response = response
        request = {**self.request, "trans_ts": self.request["trans_ts"].isoformat()}
        view = llm_context(txn_ref, request, response).model_dump(mode="json")
        return ScoreResult(True, "scored", "", response, view)


def alert_request(trans_num: str) -> dict:
    """The raw request of a transaction (card_key for the scorer only, never for the LLM)."""
    import duckdb
    from src.replay.data import GOLD_DEV_DB
    with duckdb.connect(str(GOLD_DEV_DB), read_only=True) as con:
        card_key, ts, amt, category, lat, lon = con.execute(REQUEST_SQL, [trans_num]).fetchone()
    return {"card_key": card_key, "trans_ts": ts, "amt": float(amt), "category": category,
            "merch_lat": float(lat), "merch_long": float(lon)}


def rag_parts(embed_timeout: float = 120):
    """The frozen Phase 7 retrieval: pinned index (hash-checked), embedder digest checked."""
    from src.rag.config import build_retriever
    from src.rag.corpus import load_manifest
    from src.rag.embed import OllamaEmbedder
    from src.rag.index import INDEX_DIR, check_embedder, load_index
    hashes = {d["doc_id"]: d["sha256"] for d in load_manifest()["documents"]}
    frame, embeddings, manifest = load_index(INDEX_DIR, hashes)
    embedder = OllamaEmbedder(timeout=embed_timeout)
    check_embedder(manifest, embedder)
    records = frame.set_index("chunk_id", drop=False).to_dict("index")
    return build_retriever(frame, embeddings, embedder), records, embedder


def chat_model() -> str:
    return json.loads(RAG_PREREG.read_text(encoding="utf-8"))["fingerprint"]["llm_model"]


def run_note(trans_num: str, bundle_id: str, retriever, records: dict, llm):
    """Run the baseline for one alert; returns (RunResult, request, InProcessScore)."""
    from src.agent.workflow import run_baseline
    from src.api.bundle import load_bundle
    request = alert_request(trans_num)
    score = InProcessScore(request, load_bundle(bundle_dir(bundle_id)))
    result = run_baseline(trans_num[:8], score, retriever, records=records, llm=llm)
    return result, request, score


def write_note(trans_num: str, bundle_id: str) -> str:
    from src.agent.note import render_markdown
    from src.rag.llm import OllamaChat
    retriever, records, _ = rag_parts()
    result, _, _ = run_note(trans_num, bundle_id, retriever, records, OllamaChat(model=chat_model(), timeout=300))
    return render_markdown(result.note, records, card_key=None)
