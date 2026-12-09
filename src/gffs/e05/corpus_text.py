"""E05 step 1: the v2 AML corpus (same filter, cutoff 2016-12-31) re-fetched with titles and abstracts, so concepts can be
assigned semantically and embeddings trained on pre-cutoff text only (docs/proposals/e05-concept-layer-and-gnn.md).

    python -m gffs.e05.corpus_text fetch     # resumable; pages cached gzipped under data/openalex/v2_text/
    python -m gffs.e05.corpus_text report    # -> results/e05_corpus_text.json (coverage of abstracts by year)

Leak rule carried into every later E05 step: an embedding used for a split with graph year G is trained only on texts
with publication_year <= G. Every text here is dated on or before 2016-12-31 by the query itself.
"""
from __future__ import annotations

import gzip
import json
import sys
from collections import Counter
from pathlib import Path

from gffs import aml_vocab
from gffs import literature as lit

SELECT = "id,publication_year,title,abstract_inverted_index"
CACHE = Path("data/openalex/v2_text")
CUTOFF = "2016-12-31"


def abstract_text(inv: dict | None) -> str:
    """OpenAlex abstract_inverted_index {word: [positions]} -> plain text in position order."""
    if not inv:
        return ""
    pos = sorted((p, w) for w, ps in inv.items() for p in ps)
    return " ".join(w for _, w in pos)


def slim(w: dict) -> dict:
    return {"id": w["id"].rsplit("/", 1)[-1], "year": w.get("publication_year"), "title": w.get("title") or "",
            "abstract": abstract_text(w.get("abstract_inverted_index"))}


def query_filter() -> str:
    v = aml_vocab.load(Path("config/aml_vocabulary.toml"))
    return lit.anchor_filter(v.anchor_terms, CUTOFF)


def fetch(client: lit.Client, filt: str, cache: Path = CACHE) -> dict:
    pages = cache / "pages"; pages.mkdir(parents=True, exist_ok=True)
    sp = cache / "state.json"
    st = json.loads(sp.read_text()) if sp.exists() else {"filter": filt, "select": SELECT, "next_cursor": "*",
                                                        "pages": 0, "done": False}
    if st["filter"] != filt or st["select"] != SELECT:
        raise RuntimeError(f"{sp} was built with a different query; delete {cache} to refetch")
    while not st["done"]:
        page = client._get({"filter": filt, "per_page": lit.PER_PAGE, "cursor": st["next_cursor"], "select": SELECT})
        with gzip.open(pages / f"page_{st['pages']:05d}.json.gz", "wt") as f:
            json.dump([slim(w) for w in page["results"]], f)
        st["pages"] += 1; st["reported_count"] = page["meta"].get("count")
        nxt = page["meta"].get("next_cursor") if page["results"] else None
        st["next_cursor"], st["done"] = nxt, nxt is None
        tmp = sp.with_suffix(".part"); tmp.write_text(json.dumps(st)); tmp.rename(sp)
        if st["pages"] % 50 == 0:
            print("pages", st["pages"], flush=True)
    return st


def load(cache: Path = CACHE) -> list[dict]:
    st = json.loads((cache / "state.json").read_text())
    if not st["done"]:
        raise RuntimeError("corpus fetch not finished")
    out = []
    for i in range(st["pages"]):
        with gzip.open(cache / "pages" / f"page_{i:05d}.json.gz", "rt") as f:
            out.extend(json.load(f))
    return out


def report(rows: list[dict]) -> dict:
    ids = Counter(r["id"] for r in rows)
    by_year = Counter(r["year"] for r in rows); with_abs = Counter(r["year"] for r in rows if r["abstract"])
    late = [r["id"] for r in rows if r["year"] is None or r["year"] > int(CUTOFF[:4])]
    return {"works": len(rows), "unique_ids": len(ids), "duplicate_ids": sum(n > 1 for n in ids.values()),
            "with_abstract": sum(bool(r["abstract"]) for r in rows),
            "dated_after_cutoff_or_undated": len(late),
            "by_year": {str(y): {"works": by_year[y], "with_abstract": with_abs[y]}
                        for y in sorted(y for y in by_year if y is not None)}}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "fetch"
    if cmd == "fetch":
        print(json.dumps(fetch(lit.Client(lit.api_key()), query_filter())))
    elif cmd == "report":
        rep = report(load()); Path("results/e05_corpus_text.json").write_text(json.dumps(rep, indent=1))
        print(json.dumps({k: v for k, v in rep.items() if k != "by_year"}))
