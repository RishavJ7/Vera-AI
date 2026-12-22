"""Generate submission.jsonl for the 30 canonical test pairs in expanded/test_pairs.json."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any

import composer
import config


def _load_expanded(expanded_dir: Path) -> tuple[dict, dict, dict, dict, list[dict]]:
    cats = {
        p.stem: json.loads(p.read_text(encoding="utf-8"))
        for p in (expanded_dir / "categories").glob("*.json")
    }
    merchants = {}
    for p in (expanded_dir / "merchants").glob("*.json"):
        m = json.loads(p.read_text(encoding="utf-8"))
        merchants[m["merchant_id"]] = m
    customers = {}
    for p in (expanded_dir / "customers").glob("*.json"):
        c = json.loads(p.read_text(encoding="utf-8"))
        customers[c["customer_id"]] = c
    triggers = {}
    for p in (expanded_dir / "triggers").glob("*.json"):
        t = json.loads(p.read_text(encoding="utf-8"))
        triggers[t["id"]] = t
    pairs = json.loads((expanded_dir / "test_pairs.json").read_text(encoding="utf-8"))["pairs"]
    return cats, merchants, customers, triggers, pairs


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--expanded", default="expanded")
    parser.add_argument("--out", default="submission.jsonl")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--no-llm", action="store_true")
    args = parser.parse_args()

    if args.no_llm:
        config.LLM_ENABLED = False

    expanded_dir = Path(args.expanded)
    out_path = Path(args.out)
    cats, merchants, customers, triggers, pairs = _load_expanded(expanded_dir)

    t0 = time.monotonic()

    def _run_pair(pair: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        trg = triggers[pair["trigger_id"]]
        m = merchants[pair["merchant_id"]]
        cat = cats[m["category_slug"]]
        cust = customers.get(pair["customer_id"]) if pair.get("customer_id") else None
        res = composer.compose(cat, m, trg, cust, return_meta=True)
        meta = res.pop("_meta", {})
        record = {
            "test_id": pair["test_id"],
            "body": res["body"],
            "cta": res["cta"],
            "send_as": res["send_as"],
            "suppression_key": res["suppression_key"],
            "rationale": res["rationale"],
        }
        return record, meta

    results: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(_run_pair, p): p["test_id"] for p in pairs}
        for fut in concurrent.futures.as_completed(futs):
            tid = futs[fut]
            results[tid] = fut.result()

    sources: Counter[str] = Counter()
    fallback_reasons: list[tuple[str, list[str]]] = []
    with out_path.open("w", encoding="utf-8") as fp:
        for p in pairs:
            rec, meta = results[p["test_id"]]
            src = meta.get("source", "unknown")
            sources[src] += 1
            if src != "llm":
                fallback_reasons.append((p["test_id"], meta.get("errors", [])))
            fp.write(json.dumps(rec, ensure_ascii=False) + "\n")

    elapsed = time.monotonic() - t0
    print(f"Wrote {len(pairs)} records to {out_path} in {elapsed:.2f}s")
    print(f"Sources: {dict(sources)}")
    if fallback_reasons:
        print("Non-LLM items:")
        for tid, errs in fallback_reasons:
            print(f"  {tid}: {errs}")


if __name__ == "__main__":
    main()
