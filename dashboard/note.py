"""The Phase 7 analyst note for one alert, live, when the local Ollama server runs.

The deterministic baseline of Phase 7 (src/agent/workflow.run_baseline), unchanged: the
alert is scored in process by the model that raised it (the Phase 6 scorer over the
serving snapshot, as the MCP server does), the frozen retrieval (src/rag/config.py)
searches the pinned index, and the pre-registered chat model writes the cited text. The
LLM never sees card_key, coordinates or the age_band / urban values (D4, D5), and the
rendered note does not show the card token. Without Ollama the page says the note is
not available; nothing else depends on it.
"""

import json
import socket
from pathlib import Path

import duckdb

from src.agent.context import llm_context
from src.agent.note import render_markdown
from src.agent.tools import ScoreResult
from src.agent.workflow import run_baseline
from src.api.bundle import load_bundle
from src.api.history import SnapshotStore
from src.api.scoring import score_transaction
from src.replay.data import GOLD_DEV_DB, SERVING_DB

PROJECT_ROOT = Path(__file__).resolve().parents[1]
F_BUNDLE = PROJECT_ROOT / "models" / "F"
REPLAY_BUNDLES = PROJECT_ROOT / "data" / "replay" / "primary-batch" / "bundles"
RAG_PREREG = PROJECT_ROOT / "data" / "rag" / "eval" / "preregistration.json"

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


def bundle_dir(bundle_id: str) -> Path:
    f = load_bundle(F_BUNDLE)
    return F_BUNDLE if f.bundle_id.startswith(bundle_id) else next(REPLAY_BUNDLES.glob(f"{bundle_id}*"))


class InProcessScore:
    """Phase 7's score tool, with the Phase 6 scorer in process instead of HTTP."""

    def __init__(self, request: dict, bundle):
        self.request, self.bundle = request, bundle

    def __call__(self, txn_ref: str) -> ScoreResult:
        store = SnapshotStore(SERVING_DB)
        try:
            s = score_transaction(self.bundle, store, **self.request)
        finally:
            store.close()
        response = {"model_version": self.bundle.model_version, "raw_score": s.raw_score,
                    "probability_raw": s.probability_raw, "probability_calibrated": s.probability_calibrated,
                    "alert": s.alert, "threshold": self.bundle.threshold, "reasons": s.reasons}
        request = {**self.request, "trans_ts": self.request["trans_ts"].isoformat()}
        view = llm_context(txn_ref, request, response).model_dump(mode="json")
        return ScoreResult(True, "scored", "", response, view)


def write_note(trans_num: str, bundle_id: str) -> str:
    from src.rag.config import build_retriever
    from src.rag.corpus import load_manifest
    from src.rag.embed import OllamaEmbedder
    from src.rag.index import INDEX_DIR, check_embedder, load_index
    from src.rag.llm import OllamaChat

    with duckdb.connect(str(GOLD_DEV_DB), read_only=True) as con:
        card_key, ts, amt, category, lat, lon = con.execute(REQUEST_SQL, [trans_num]).fetchone()
    request = {"card_key": card_key, "trans_ts": ts, "amt": float(amt), "category": category,
               "merch_lat": float(lat), "merch_long": float(lon)}
    bundle = load_bundle(bundle_dir(bundle_id))
    hashes = {d["doc_id"]: d["sha256"] for d in load_manifest()["documents"]}
    frame, embeddings, manifest = load_index(INDEX_DIR, hashes)
    embedder = OllamaEmbedder()
    check_embedder(manifest, embedder)
    records = frame.set_index("chunk_id", drop=False).to_dict("index")
    model = json.loads(RAG_PREREG.read_text(encoding="utf-8"))["llm_model"]
    result = run_baseline(trans_num[:8], InProcessScore(request, bundle),
                          build_retriever(frame, embeddings, embedder), OllamaChat(model=model), records)
    return render_markdown(result.note, records, card_key=None)
