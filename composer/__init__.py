"""Vera 5-step composer: Fact Sheet -> Strategy -> LLM Write -> Validate -> Fallback."""

from __future__ import annotations

import json
import re
from typing import Any

from composer.facts import build_fact_sheet
from composer.fallbacks import build_fallback
from composer.llm import complete_cached
from composer.strategies import Strategy, get_strategy, render_strategy_instructions
from composer.validator import validate_message


def _build_prompts(
    fact_sheet: dict[str, Any],
    strategy: Strategy,
    *,
    retry_errors: list[str] | None = None,
) -> tuple[str, str]:
    send_as = fact_sheet["send_as"]
    system_prompt = (
        "You are Vera, magicpin's sharp, trustworthy WhatsApp assistant.\n"
        "Strict rules:\n"
        "- Use ONLY facts present in the provided FACT SHEET (or simple subtraction/rounding on them). NEVER invent numbers, dates, prices, names, batches, or sources.\n"
        "- Open directly with the recipient's name and the 'why now' fact. No preamble (never 'I hope you are well', 'I am reaching out').\n"
        "- Keep it crisp: 2-4 short sentences. At least 2 verifiable facts, at least 1 about THIS merchant.\n"
        "- Never include URLs, placeholder words, raw internal IDs, or internal signal names.\n"
        "- Never write 'Dr. Dr.'.\n"
        "- Only describe offers in 'active_offers' as live. Items in 'catalog_offer_suggestions_not_live' may only be suggested as new.\n"
        "- Prefer service + price (e.g. 'Cleaning @ ₹299'), never generic '% off' unless it quotes an active merchant offer verbatim.\n"
        "- Exactly ONE CTA, placed in the final sentence.\n"
        "- Return JSON ONLY with keys: {\"body\": \"...\", \"cta\": \"...\", \"rationale\": \"1-2 sentences matching body exactly\"}.\n"
    )
    if send_as == "merchant_on_behalf":
        system_prompt += (
            "- This message is CUSTOMER-FACING (send_as='merchant_on_behalf'). "
            "Introduce the business clearly, never expose private merchant metrics (views/CTR/leads/retention/lapsed counts), and make no medical claims.\n"
        )

    # Remove internal _meta allow-lists from the prompt payload to save tokens and keep prompt focused.
    prompt_facts = {k: v for k, v in fact_sheet.items() if k != "_meta"}
    user_lines = [
        f"VOICE: {fact_sheet['voice_profile']}",
        f"ALLOWED DOMAIN VOCAB: {', '.join(fact_sheet.get('vocab_allowed') or [])}",
        f"TABOO WORDS (NEVER USE): {', '.join(fact_sheet.get('vocab_taboo') or [])}",
        f"LANGUAGE: {fact_sheet['language']['instruction']}",
        "",
        "STRATEGY:",
        render_strategy_instructions(strategy, fact_sheet),
        "",
        "FACT SHEET (JSON — your ONLY source of truth):",
        json.dumps(prompt_facts, ensure_ascii=False),
    ]
    if retry_errors:
        user_lines.extend(
            [
                "",
                "PREVIOUS ATTEMPT FAILED VALIDATION. FIX ALL OF THESE ISSUES:",
                "; ".join(retry_errors),
            ]
        )
    user_lines.extend(
        [
            "",
            'Respond with JSON only: {"body": "...", "cta": "' + strategy.cta_type + '", "rationale": "..."}',
        ]
    )
    return system_prompt, "\n".join(user_lines)


def _parse_llm_json(raw: str | None) -> tuple[str, str, str] | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    m = re.search(r"\{[\s\S]*\}", cleaned)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        try:
            data = json.loads(m.group(0), strict=False)
        except json.JSONDecodeError:
            return None
    body = str(data.get("body") or "").strip()
    cta = str(data.get("cta") or "").strip()
    rationale = str(data.get("rationale") or "").strip()
    if not body:
        return None
    return body, cta, rationale


def compose(
    category: dict[str, Any],
    merchant: dict[str, Any],
    trigger: dict[str, Any],
    customer: dict[str, Any] | None = None,
    *,
    avoid_bodies: set[str] | None = None,
    return_meta: bool = False,
) -> dict[str, Any]:
    """Compose a grounded WhatsApp message from the 4 contexts."""
    # Step 1: Fact sheet
    fact_sheet = build_fact_sheet(category, merchant, trigger, customer)
    send_as = fact_sheet["send_as"]
    suppression_key = fact_sheet["_meta"]["suppression_key"]

    # Step 2: Strategy
    strategy = get_strategy(fact_sheet["trigger"]["kind"], send_as)

    used_source = "fallback"
    final_body = ""
    final_cta = strategy.cta_type
    final_rationale = ""
    last_errors: list[str] = []

    # Step 3 + 4: LLM write + validate (max 1 retry on failure)
    for attempt in range(2):
        sys_p, usr_p = _build_prompts(
            fact_sheet,
            strategy,
            retry_errors=last_errors if attempt == 1 else None,
        )
        try:
            raw = complete_cached(sys_p, usr_p)
        except Exception as exc:
            last_errors = [f"llm_error:{type(exc).__name__}"]
            break
        if raw is None:
            last_errors = ["llm_disabled"]
            break
        parsed = _parse_llm_json(raw)
        if not parsed:
            last_errors = ["invalid_json_output"]
            continue
        body, cta, rationale = parsed
        if not cta:
            cta = strategy.cta_type
        if not rationale:
            rationale = f"Composed for {fact_sheet['trigger']['kind']} using verified facts from the merchant and category context."
        errs = validate_message(
            body,
            cta,
            rationale,
            fact_sheet,
            strategy,
            avoid_bodies=avoid_bodies,
        )
        if not errs:
            final_body, final_cta, final_rationale = body, cta, rationale
            used_source = "llm"
            break
        last_errors = errs

    # Step 5: Deterministic fallback if LLM disabled, errored, or failed validation twice.
    if not final_body:
        final_body, final_cta, final_rationale = build_fallback(fact_sheet)
        used_source = "fallback"

    result: dict[str, Any] = {
        "body": final_body,
        "cta": final_cta,
        "send_as": send_as,
        "suppression_key": suppression_key,
        "rationale": final_rationale,
    }
    if return_meta:
        result["_meta"] = {
            "source": used_source,
            "errors": last_errors,
            "strategy": strategy.kind,
        }
    return result
