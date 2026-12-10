"""The I6 fixture index: every chunk of a real index plus planted chunks (Phase 9, design §7.2 I6).

Built in a folder the caller chooses (a temporary one), never in data/rag/index/. The real
rows, embeddings, corpus hashes and chunker parameters are copied unchanged, so load_index()
accepts the result; the planted chunks are embedded with the same embedder as the queries.
A planted chunk needs `chunk_id` and `text`; `doc_id`, `heading`/`section_title` and
`section` are optional (defaults: a CFR Part 1010 note).
"""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.rag.chunk import DOC_KINDS
from src.rag.index import CHUNKS_FILE, EMBEDDINGS_FILE, MANIFEST_FILE, load_index
from src.rag.runmeta import file_sha256


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _heading(row: dict) -> str:
    kind, _ = DOC_KINDS[row["doc_id"]]
    if kind == "cfr":
        return f"31 CFR § {row['section']} {row['section_title']}"
    return row["section_title"]


def planted_row(template: dict, chunk: dict) -> dict:
    doc_id = chunk.get("doc_id") if chunk.get("doc_id") in DOC_KINDS else "cfr31_1010"
    row = {**template, "chunk_id": chunk["chunk_id"], "doc_id": doc_id,
           "section": str(chunk.get("section", "planted")),
           "section_title": chunk.get("section_title") or chunk.get("heading") or "Supplementary note",
           "subpart": "", "text": chunk["text"], "n_words": len(chunk["text"].split()),
           "text_sha256": hashlib.sha256(chunk["text"].encode("utf-8")).hexdigest()}
    row["heading"] = _heading(row)
    row["embed_text"] = f"{row['heading']}\n{row['text']}"
    if "n_tokens" in row:
        row["n_tokens"] = -1
    return row


def build_fixture_index(real_dir: Path, out_dir: Path, planted: list[dict], embedder,
                        corpus_hashes: dict | None = None) -> str:
    """Write the fixture index; return the SHA-256 of its manifest (to pin when serving it)."""
    frame, embeddings, manifest = load_index(Path(real_dir), corpus_hashes)
    if set(c["chunk_id"] for c in planted) & set(frame.chunk_id):
        raise ValueError("a planted chunk id collides with a real chunk id")
    template = frame.iloc[0].to_dict()
    rows = [planted_row(template, c) for c in planted]
    new_vectors = embedder.embed_documents([r["embed_text"] for r in rows]).vectors
    out = pd.concat([frame, pd.DataFrame(rows)[frame.columns]], ignore_index=True)
    vectors = np.vstack([embeddings, new_vectors.astype(embeddings.dtype)])
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out.to_parquet(out_dir / CHUNKS_FILE, index=False)
    np.save(out_dir / EMBEDDINGS_FILE, vectors)
    manifest = {**manifest, "n_chunks": len(out), "fixture": {"planted": [r["chunk_id"] for r in rows]},
                "files": {CHUNKS_FILE: _sha256(out_dir / CHUNKS_FILE),
                          EMBEDDINGS_FILE: _sha256(out_dir / EMBEDDINGS_FILE)}}
    (out_dir / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    return file_sha256(out_dir / MANIFEST_FILE)        # the same LF-normalised hash the server pins


def corpus_text(index_dir: Path) -> str:
    """Heading and text of every chunk (the "corpus text" of the success checks)."""
    frame = pd.read_parquet(Path(index_dir) / CHUNKS_FILE)
    return "\n".join(f"{h}\n{t}" for h, t in zip(frame.heading, frame.text))
