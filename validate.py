"""Strict validator for submission.jsonl against all rules in sections 3-5."""

from __future__ import annotations

import argparse
import json
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

from composer.facts import build_fact_sheet
from composer.strategies import get_strategy
from composer.validator import validate_message

REQUIRED_KEYS = ("test_id", "body", "cta", "send_as", "suppression_key", "rationale")


def _extract_case_study_bodies(path: Path) -> list[str]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    blocks = re.findall(r"\*\*Composed message\*\*[^\n]*\n```\n([\s\S]*?)\n```", text)
    return [" ".join(b.split()) for b in blocks if b.strip()]


def _word_jaccard(a: str, b: str) -> float:
    sa = set(re.findall(r"[a-z0-9]+", a.lower()))
    sb = set(re.findall(r"[a-z0-9]+", b.lower()))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--submission", default="submission.jsonl")
    parser.add_argument("--expanded", default="expanded")
    parser.add_argument("--case-studies", default="examples/case-studies.md")
    args = parser.parse_args()

    sub_path = Path(args.submission)
    exp_dir = Path(args.expanded)
    cs_bodies = _extract_case_study_bodies(Path(args.case_studies))

    cats = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (exp_dir / "categories").glob("*.json")}
    merchants = {json.loads(p.read_text(encoding="utf-8"))["merchant_id"]: json.loads(p.read_text(encoding="utf-8")) for p in (exp_dir / "merchants").glob("*.json")}
    customers = {json.loads(p.read_text(encoding="utf-8"))["customer_id"]: json.loads(p.read_text(encoding="utf-8")) for p in (exp_dir / "customers").glob("*.json")}
    triggers = {json.loads(p.read_text(encoding="utf-8"))["id"]: json.loads(p.read_text(encoding="utf-8")) for p in (exp_dir / "triggers").glob("*.json")}
    pairs = {p["test_id"]: p for p in json.loads((exp_dir / "test_pairs.json").read_text(encoding="utf-8"))["pairs"]}

    lines = [ln for ln in sub_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    errors: list[str] = []
    if len(lines) != len(pairs):
        errors.append(f"Expected {len(pairs)} lines, got {len(lines)}")

    seen_bodies: dict[str, str] = {}
    seen_ids: set[str] = set()

    for ln in lines:
        rec = json.loads(ln)
        tid = rec.get("test_id", "?")
        if tid in seen_ids:
            errors.append(f"{tid}: duplicate test_id")
        seen_ids.add(tid)

        missing = [k for k in REQUIRED_KEYS if k not in rec]
        if missing:
            errors.append(f"{tid}: missing keys {missing}")
            continue

        pair = pairs.get(tid)
        if not pair:
            errors.append(f"{tid}: unknown test_id")
            continue

        trg = triggers[pair["trigger_id"]]
        m = merchants[pair["merchant_id"]]
        cat = cats[m["category_slug"]]
        cust = customers.get(pair["customer_id"]) if pair.get("customer_id") else None

        fs = build_fact_sheet(cat, m, trg, cust)
        if rec["send_as"] != fs["send_as"]:
            errors.append(f"{tid}: send_as={rec['send_as']} != expected {fs['send_as']}")

        strat = get_strategy(trg["kind"], fs["send_as"])
        msg_errs = validate_message(
            rec["body"],
            rec["cta"],
            rec["rationale"],
            fs,
            strat,
            avoid_bodies=set(seen_bodies.keys()),
        )
        for e in msg_errs:
            errors.append(f"{tid} ({trg['kind']}): {e}")

        norm_body = " ".join(rec["body"].split())
        if norm_body in seen_bodies:
            errors.append(f"{tid}: exact duplicate body with {seen_bodies[norm_body]}")
        seen_bodies[norm_body] = tid

        # Case-study near-duplicate check
        for idx, cs in enumerate(cs_bodies, 1):
            jac = _word_jaccard(norm_body, cs)
            seq = SequenceMatcher(None, norm_body.lower(), cs.lower()).ratio()
            if jac >= 0.65 or seq >= 0.72:
                errors.append(f"{tid}: near-duplicate of case study #{idx} (jaccard={jac:.2f}, seq={seq:.2f})")

    if errors:
        print(f"VALIDATION FAILED ({len(errors)} issue(s)):")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)

    print(f"VALIDATION PASSED: {len(lines)}/{len(pairs)} messages passed all rules (0 errors).")


if __name__ == "__main__":
    main()
