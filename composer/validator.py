"""Step 4: Deterministic message validator against all rules in sections 3-5."""

from __future__ import annotations

import re
from typing import Any

from composer.facts import RAW_SIGNAL_PATTERNS
from composer.strategies import Strategy

PREAMBLE_PATTERNS = [
    r"\bi hope (?:you are|you're|this finds you)\b",
    r"\bhope you(?:'re| are) doing well\b",
    r"\bi(?:'m| am) reaching out\b",
    r"\bgreetings of the day\b",
    r"\bgood (?:morning|afternoon|evening),?\s+hope\b",
]

MEDICAL_CLAIM_PATTERNS = [
    r"\bcures?\b",
    r"\bguaranteed?\b",
    r"\b100%\s*safe\b",
    r"\bprevent(?:s|ing)?\s+(?:heart|disease|diabetes|cancer|cavities|decay)\b",
    r"\bdiagnos(?:e|es|ed|is)\b",
    r"\bno side effects\b",
]

URL_PATTERN = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
INTERNAL_ID_PATTERN = re.compile(
    r"\b(?:m_\d{3}_\w+|c_\d{3}_\w+|trg_\d{3}_\w+|d_\d{4}W\d{2}_\w+|o_[a-z0-9]+_\d{3}|pc_[a-z_]+)\b"
)
DEVANAGARI_PATTERN = re.compile(r"[\u0900-\u097F]")
HINGLISH_MARKERS = re.compile(
    r"\b(?:aap|aapke|apke|aapki|aapka|hai|hain|mein|main|ke|ki|ka|ko|se|bhi|ya|aur|kya|abhi|karein|bhej|bheju|kal|aaj|namaste|ji|haan|nahi|theek|slot|ready|bataiye|batao|dekhna|chah|sakte|sakti|liye|pe|par)\b",
    re.IGNORECASE,
)


def _split_sentences(text: str) -> list[str]:
    # Protect common abbreviations like Dr., p.14, ₹1,499, e.g.
    tmp = re.sub(r"\b(Dr|Mr|Mrs|Ms|vs|p|No)\.", r"\1<DOT>", text)
    tmp = re.sub(r"(\d)\.(\d)", r"\1<DOT>\2", tmp)
    # Split on sentence-ending punctuation followed by whitespace or end.
    parts = re.split(r"(?<=[.!?])\s+", tmp.strip())
    return [p.replace("<DOT>", ".").strip() for p in parts if p.strip()]


def _extract_body_numbers(body: str) -> list[str]:
    # Strip known non-fact numeric tokens like "₹" formatting commas, "W17", "6pm" -> "6", "p.14" -> "14".
    cleaned = body.replace(",", "")
    nums: list[str] = []
    for m in re.finditer(r"\d+(?:\.\d+)?", cleaned):
        val = m.group(0)
        # Skip single-digit clock/slot selectors or hyphenated small descriptors handled by allowed_numbers.
        if "." in val:
            val = val.rstrip("0").rstrip(".")
        nums.append(val)
    return nums


def validate_message(
    body: str,
    cta: str,
    rationale: str,
    fact_sheet: dict[str, Any],
    strategy: Strategy,
    *,
    avoid_bodies: set[str] | None = None,
    check_case_study_similarity: bool = False,
) -> list[str]:
    """Return a list of validation errors (empty list means valid)."""
    errors: list[str] = []
    text = (body or "").strip()
    if not text:
        return ["empty_body"]
    if not (rationale or "").strip():
        errors.append("missing_rationale")

    low = text.lower()

    # No URLs (api-call-examples.md F.4 penalizes URLs -3)
    if URL_PATTERN.search(text):
        errors.append("url_in_body")

    # Never print placeholder text
    if "placeholder" in low or "metric_or_topic" in low:
        errors.append("placeholder_text_leaked")

    # Never "Dr. Dr."
    if re.search(r"\bdr\.?\s+dr\.?\b", low):
        errors.append("double_dr_prefix")

    # No preamble
    for pat in PREAMBLE_PATTERNS:
        if re.search(pat, low):
            errors.append(f"preamble_detected:{pat}")
            break

    # Internal IDs / raw signal names
    if INTERNAL_ID_PATTERN.search(text):
        errors.append("internal_id_leaked")
    for fid in fact_sheet.get("_meta", {}).get("forbidden_ids", []):
        if fid in text:
            errors.append(f"forbidden_id_leaked:{fid}")
            break
    for sig in RAW_SIGNAL_PATTERNS:
        if sig in low:
            errors.append(f"raw_signal_leaked:{sig}")
            break

    # Taboo words
    for taboo in fact_sheet.get("vocab_taboo") or []:
        if taboo and re.search(r"\b" + re.escape(taboo.lower()) + r"\b", low):
            errors.append(f"taboo_word:{taboo}")

    # "% off" ban unless quoting an explicit active offer that has "%"
    active_titles_low = " ".join((o.get("title") or "").lower() for o in fact_sheet.get("active_offers") or [])
    if re.search(r"\b\d+%\s*off\b", low) and not re.search(r"\b\d+%\s*off\b", active_titles_low):
        errors.append("percent_off_generic_offer")

    # Numeric traceability
    allowed = set(fact_sheet.get("_meta", {}).get("allowed_numbers", []))
    # Always allow 0..10 small counts like "2-min", "1/2", "3 lines"
    allowed.update(str(i) for i in range(0, 11))
    # Also allow "15", "24", "30", "48", "60", "90" only if in fact sheet? No — strict!
    untraced = []
    for num in _extract_body_numbers(text):
        if num not in allowed:
            # Allow integer rounding of a float in allowed
            try:
                f = float(num)
                if str(int(round(f))) in allowed:
                    continue
            except ValueError:
                pass
            untraced.append(num)
    if untraced:
        errors.append(f"untraced_numbers:{','.join(sorted(set(untraced)))}")

    # Source citation required for research/compliance/alerts/cde
    if strategy.require_source_citation:
        src = (fact_sheet.get("_meta", {}).get("source_citation") or "").strip()
        if src:
            # Require at least the core publisher/journal token (first word or key identifier) to appear
            core_tokens = [t for t in re.split(r"[\s,]+", src) if len(t) >= 3 and not t.isdigit()]
            if not any(t.lower() in low for t in core_tokens[:3]):
                errors.append(f"missing_source_citation:{src}")

    # Customer-facing strict privacy + medical safety
    if fact_sheet.get("send_as") == "merchant_on_behalf":
        biz = (fact_sheet.get("merchant_public", {}).get("business_name") or "").lower()
        biz_first = biz.split()[0] if biz else ""
        if biz_first and len(biz_first) >= 3 and biz_first not in low and "dr." not in low:
            errors.append("customer_msg_missing_business_intro")
        for pat in MEDICAL_CLAIM_PATTERNS:
            if re.search(pat, low):
                errors.append(f"customer_medical_claim:{pat}")
                break
        for priv in ("ctr", "peer median", "lapsed", "churn", "views", "leads", "directions", "retention"):
            if re.search(r"\b" + re.escape(priv) + r"\b", low):
                errors.append(f"customer_leaked_private_metric:{priv}")
                break

    # CTA placement: ask must be in the last sentence (and only one ask).
    sents = _split_sentences(text)
    if sents:
        last = sents[-1].lower()
        has_cta_marker = (
            "?" in last
            or "reply " in last
            or "yes" in last
            or "stop" in last
            or "confirm" in last
            or "tell us" in last
            or "bataiye" in last
            or "batao" in last
            or "let me know" in last
        )
        if not has_cta_marker:
            errors.append("cta_not_in_last_sentence")
        # Detect multiple separate question sentences
        q_count = sum(1 for s in sents if "?" in s)
        if q_count > 1:
            errors.append("multiple_ctas_detected")
        # Detect conflicting YES/STOP + open question earlier
        if any("reply yes" in s.lower() for s in sents[:-1]):
            errors.append("cta_buried_before_last_sentence")

    # Language check
    lang_code = (fact_sheet.get("language") or {}).get("code", "en")
    if DEVANAGARI_PATTERN.search(text):
        errors.append("devanagari_script_used")
    if lang_code == "hi" and not HINGLISH_MARKERS.search(text):
        errors.append("expected_roman_hinglish")

    # Anti-repetition
    if avoid_bodies and text in avoid_bodies:
        errors.append("repeated_body")

    return errors
