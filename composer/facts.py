"""Step 1: Deterministic fact-sheet builder from the 4 context layers.

Only facts extracted here may appear in a composed message.
"""

from __future__ import annotations

import re
from typing import Any

# Category voice notes (concise register hints).
CATEGORY_VOICES: dict[str, str] = {
    "dentists": (
        "Clinical peer to peer. Respectful collegial. Technical terms welcome "
        "(fluoride varnish, caries, scaling, IOPA, RVG, CAD/CAM, aligner, bruxism). "
        "Address owner as 'Dr. {clean_name}' (never 'Dr. Dr.'). No retail hype or promotional tone."
    ),
    "salons": (
        "Warm, practical, approachable expert. Fellow operator register. "
        "Domain terms welcome (balayage, keratin, smoothening, hair spa, bridal trial). "
        "No miracle/guaranteed-glow hype."
    ),
    "restaurants": (
        "Crisp operator-to-operator voice, respectful of a busy kitchen. "
        "Use covers, footfall, AOV, delivery vs dine-in, weekend brunch, thali naturally. "
        "No fluffy hype."
    ),
    "gyms": (
        "Coaching, disciplined, practical, zero shaming or guilt-tripping. "
        "Use footfall, churn, trial-to-paid, PT sessions, retention, HIIT/yoga naturally. "
        "Never promise rapid/guaranteed weight loss."
    ),
    "pharmacies": (
        "Precise, calm, trustworthy neighbourhood pharmacist tone. "
        "Use molecule, batch, OTC, Schedule H/H1, MRP, generic/branded, chronic Rx naturally. "
        "No alarmism, no miracle claims."
    ),
}

# Raw signal prefixes/names that must never appear verbatim in outbound copy.
RAW_SIGNAL_PATTERNS = [
    "stale_posts",
    "ctr_below_peer_median",
    "high_risk_adult_cohort",
    "engaged_in_last_48h",
    "engaged_in_last_24h",
    "renewal_due_soon",
    "perf_dip_severe",
    "perf_dip_post_expiry",
    "unverified_gbp",
    "dormant_with_vera",
    "no_active_offers",
    "high_engagement",
    "above_peer_median_calls",
    "above_peer_calls",
    "above_peer_ctr",
    "growing_views_7d",
    "winback_eligible",
    "new_merchant",
    "trial_ending_soon",
    "ipl_eligible_locality",
    "high_volume",
    "stable_growth",
    "seasonal_dip_apr_may",
    "no_recent_post",
    "high_retention",
    "active_planning",
    "boutique_segment",
    "compliance_aware",
    "high_repeat_rate",
    "no_recent_conversation",
    "delivery_not_set_up",
    "placeholder",
    "metric_or_topic",
]


def clean_owner_name(raw_name: str | None) -> str:
    """Strip any leading Dr./Dr prefix so callers never produce 'Dr. Dr.'."""
    name = (raw_name or "").strip()
    if not name:
        return ""
    while True:
        low = name.lower()
        if low.startswith("dr."):
            name = name[3:].strip()
        elif low.startswith("dr "):
            name = name[3:].strip()
        else:
            break
    return name


def clean_customer_name(raw_name: str | None) -> tuple[str, str | None]:
    """Return (display_first_name, parent_name_if_any)."""
    name = (raw_name or "").strip()
    if not name or name.startswith("("):
        return "there", None
    parent_match = re.search(r"\(parent:\s*([^)]+)\)", name, flags=re.IGNORECASE)
    if parent_match:
        parent = parent_match.group(1).strip()
        child = name[: parent_match.start()].strip()
        return child or name, parent
    return name, None


def format_salutation(category_slug: str, owner_first_name: str | None, business_name: str) -> str:
    clean = clean_owner_name(owner_first_name)
    if clean:
        if category_slug == "dentists":
            return f"Dr. {clean}"
        return clean
    return business_name or "there"


def _fmt_pct(val: float | int | None, signed: bool = False) -> str | None:
    if val is None or not isinstance(val, (int, float)):
        return None
    pct = round(val * 100, 1)
    if abs(pct - round(pct)) < 0.05:
        num = f"{int(round(pct))}"
    else:
        num = f"{pct:.1f}"
    if signed and pct > 0:
        return f"+{num}%"
    return f"{num}%"


def _clean_taboos(voice: dict[str, Any]) -> list[str]:
    raw = list(voice.get("vocab_taboo") or []) + list(voice.get("taboos") or [])
    cleaned: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        # Strip explanatory parentheticals like "(use only when actually applicable)"
        base = re.sub(r"\s*\([^)]*\)", "", item).strip()
        if base and base.lower() not in [c.lower() for c in cleaned]:
            cleaned.append(base)
    return cleaned


def _parse_signals(signals: list[str]) -> list[dict[str, Any]]:
    """Turn internal signal tokens into safe plain-language facts."""
    parsed: list[dict[str, Any]] = []
    for s in signals or []:
        if not isinstance(s, str):
            continue
        m = re.match(r"^stale_posts:(\d+)d$", s)
        if m:
            parsed.append({"kind": "stale_posts", "days": int(m.group(1)), "fact": f"last Google post was {m.group(1)} days ago"})
            continue
        m = re.match(r"^renewal_due_soon:(\d+)d$", s)
        if m:
            parsed.append({"kind": "renewal_due_soon", "days": int(m.group(1)), "fact": f"subscription renews in {m.group(1)} days"})
            continue
        m = re.match(r"^dormant_with_vera_(\d+)d$", s)
        if m:
            parsed.append({"kind": "dormant_with_vera", "days": int(m.group(1)), "fact": f"no message exchanged with Vera in {m.group(1)} days"})
            continue
        if s == "ctr_below_peer_median":
            parsed.append({"kind": "ctr_below_peer", "fact": "CTR is below the category peer median"})
        elif s == "high_risk_adult_cohort":
            parsed.append({"kind": "high_risk_adult_cohort", "fact": "clinic has a high-risk adult patient cohort"})
        elif s == "unverified_gbp":
            parsed.append({"kind": "unverified_gbp", "fact": "Google Business Profile is not yet verified"})
        elif s == "no_active_offers":
            parsed.append({"kind": "no_active_offers", "fact": "no live offers currently running"})
        elif s == "seasonal_dip_apr_may":
            parsed.append({"kind": "seasonal_dip_apr_may", "fact": "April-May is an expected seasonal acquisition lull"})
        elif s == "delivery_not_set_up":
            parsed.append({"kind": "delivery_not_set_up", "fact": "home delivery is not set up yet"})
        elif s == "above_peer_ctr":
            parsed.append({"kind": "above_peer_ctr", "fact": "CTR is above the category peer median"})
        elif s == "above_peer_calls" or s == "above_peer_median_calls":
            parsed.append({"kind": "above_peer_calls", "fact": "call volume is above the category peer median"})
        elif s == "high_repeat_rate":
            parsed.append({"kind": "high_repeat_rate", "fact": "repeat customer rate is strong"})
        elif s == "high_retention":
            parsed.append({"kind": "high_retention", "fact": "member retention is strong"})
        elif s == "no_recent_post":
            parsed.append({"kind": "no_recent_post", "fact": "no recent Google post"})
    return parsed


def _resolve_digest_item(category: dict[str, Any], trigger: dict[str, Any]) -> dict[str, Any] | None:
    payload = trigger.get("payload") or {}
    digest = category.get("digest") or []

    # Direct inline item
    if isinstance(payload.get("top_item"), dict):
        return payload["top_item"]

    # Resolve by ID fields
    for id_key in ("top_item_id", "digest_item_id", "alert_id"):
        target_id = payload.get(id_key)
        if target_id:
            for item in digest:
                if item.get("id") == target_id:
                    return dict(item)

    # Auto-attach relevant digest item by trigger kind when not explicitly linked by ID.
    kind = (trigger.get("kind") or "").lower()
    kind_to_digest_id = {
        "ipl_match_today": "d_2026W17_ipl_window",
        "seasonal_perf_dip": "d_2026W17_resolution_window",
        "category_seasonal": "d_2026W17_summer_demand",
    }
    if kind in kind_to_digest_id:
        for item in digest:
            if item.get("id") == kind_to_digest_id[kind]:
                return dict(item)

    # For knowledge/alert/compliance/seasonal triggers (especially placeholders), pick best matching digest item.
    preferred_digest_kinds = {
        "research_digest": ("research", "trend", "compliance", "tech", "seasonal"),
        "regulation_change": ("compliance", "alert", "research"),
        "supply_alert": ("alert", "supply", "compliance"),
        "cde_opportunity": ("cde", "tech", "research"),
        "category_seasonal": ("seasonal", "trend"),
        "seasonal_perf_dip": ("seasonal",),
    }.get(kind)
    if preferred_digest_kinds and digest:
        if payload.get("placeholder") or kind in ("research_digest", "regulation_change", "supply_alert", "cde_opportunity"):
            for dk in preferred_digest_kinds:
                for item in digest:
                    if item.get("kind") == dk:
                        return dict(item)
            return dict(digest[0])

    return None


def _determine_language(
    send_as: str,
    merchant: dict[str, Any],
    customer: dict[str, Any] | None,
) -> dict[str, str]:
    if send_as == "merchant_on_behalf" and customer:
        pref = ((customer.get("identity") or {}).get("language_pref") or "en").strip().lower()
        if "hi" in pref and "en" in pref:
            return {"code": "hi-en", "instruction": "Use natural Roman-script Hinglish (Hindi-English code-mix) matching the customer's preference. No Devanagari script."}
        if pref == "hi":
            return {"code": "hi", "instruction": "Use natural, respectful Roman-script Hinglish (mostly Hindi in English letters, clear medical/service terms). No Devanagari script."}
        if "ta" in pref and "en" in pref:
            return {"code": "en-mix", "instruction": "Use warm English with light respectful phrasing (optional single natural Tamil greeting like 'Vanakkam' only if natural). Keep body mostly clear English."}
        if "te" in pref and "en" in pref:
            return {"code": "en-mix", "instruction": "Use warm English with approachable Indian phrasing. Keep body clear English."}
        if "kn" in pref and "en" in pref:
            return {"code": "en-mix", "instruction": "Use warm English with approachable Indian phrasing. Keep body clear English."}
        return {"code": "en", "instruction": "Use clear, concise English."}

    langs = [str(l).lower() for l in ((merchant.get("identity") or {}).get("languages") or ["en"])]
    if "hi" in langs and "en" in langs:
        return {"code": "hi-en", "instruction": "English primary with light, natural Roman-script Hinglish phrasing where it fits the category (keep clinical/compliance messages crisp English or very light Hinglish). No Devanagari script."}
    if "hi" in langs:
        return {"code": "hi", "instruction": "Use natural Roman-script Hinglish. No Devanagari script."}
    return {"code": "en", "instruction": "Use clear, concise English."}


def _extract_numbers_from_obj(obj: Any, out: set[str]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        # Store both raw and common rounded/percentage forms.
        if isinstance(obj, float):
            out.add(f"{obj:g}")
            if 0 < abs(obj) < 1:
                pct = obj * 100
                out.add(f"{pct:.1f}".rstrip("0").rstrip("."))
                out.add(f"{int(round(pct))}")
            out.add(str(int(round(obj))))
            out.add(f"{obj:.1f}".rstrip("0").rstrip("."))
            out.add(f"{obj:.2f}".rstrip("0").rstrip("."))
        else:
            out.add(str(obj))
            out.add(f"{obj:,}")
    elif isinstance(obj, str):
        for m in re.findall(r"\d[\d,]*(?:\.\d+)?", obj):
            clean = m.replace(",", "")
            out.add(clean)
            if "." in clean:
                out.add(clean.rstrip("0").rstrip("."))
        # Also expose 12-hour clock equivalents for ISO times like 19:30 -> 7:30
        for hm in re.finditer(r"T(\d{2}):(\d{2})", obj):
            hh, mm = int(hm.group(1)), hm.group(2)
            out.add(str(hh))
            if hh > 12:
                out.add(str(hh - 12))
            elif hh == 0:
                out.add("12")
            out.add(mm.lstrip("0") or "0")
        # Strip leading zeros from day/month parts in ISO dates like 2026-04-08 -> 8
        for dm in re.finditer(r"\b\d{4}-(\d{2})-(\d{2})\b", obj):
            out.add(str(int(dm.group(1))))
            out.add(str(int(dm.group(2))))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            # Include numeric thresholds embedded in metric keys (e.g. lapsed_180d_plus, retention_6mo_pct).
            if isinstance(k, str):
                for m in re.findall(r"\d+", k):
                    out.add(m)
            _extract_numbers_from_obj(v, out)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _extract_numbers_from_obj(item, out)


def build_fact_sheet(
    category: dict[str, Any],
    merchant: dict[str, Any],
    trigger: dict[str, Any],
    customer: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a strictly grounded, deterministic fact sheet from the 4 contexts."""
    slug = (category.get("slug") or merchant.get("category_slug") or "general").lower()
    scope = (trigger.get("scope") or "merchant").lower()
    send_as = "merchant_on_behalf" if scope == "customer" and customer is not None else "vera"
    kind = (trigger.get("kind") or "generic").lower()
    payload = trigger.get("payload") or {}
    is_placeholder = bool(payload.get("placeholder"))

    identity = merchant.get("identity") or {}
    owner_raw = identity.get("owner_first_name")
    owner_clean = clean_owner_name(owner_raw)
    biz_name = (identity.get("name") or "your business").strip()
    locality = (identity.get("locality") or "").strip()
    city = (identity.get("city") or "").strip()
    salutation = format_salutation(slug, owner_raw, biz_name)

    voice = category.get("voice") or {}
    taboos = _clean_taboos(voice)
    language = _determine_language(send_as, merchant, customer)

    # Trigger payload facts (strip internal placeholder keys).
    trigger_facts: dict[str, Any] = {}
    for k, v in payload.items():
        if k in ("placeholder", "metric_or_topic", "merchant_id", "customer_id"):
            continue
        trigger_facts[k] = v

    # Resolved digest item (merchant-facing knowledge/alert/compliance/cde).
    digest_item = None if send_as == "merchant_on_behalf" else _resolve_digest_item(category, trigger)

    # Offers: strictly separate live merchant offers vs category catalog suggestions.
    active_offers = [
        {"title": o.get("title"), "started": o.get("started")}
        for o in (merchant.get("offers") or [])
        if o.get("status") == "active" and o.get("title")
    ]
    expired_offers = [
        {"title": o.get("title"), "ended": o.get("ended")}
        for o in (merchant.get("offers") or [])
        if o.get("status") in ("expired", "paused") and o.get("title")
    ]
    catalog_offers = [
        {"title": o.get("title"), "value": o.get("value"), "type": o.get("type")}
        for o in (category.get("offer_catalog") or [])
        if o.get("title")
    ]

    # Exact slots (never recompute weekdays or dates).
    slots = list(payload.get("available_slots") or payload.get("next_session_options") or [])

    fact_sheet: dict[str, Any] = {
        "category_slug": slug,
        "category_display": category.get("display_name") or slug,
        "voice_profile": CATEGORY_VOICES.get(slug, voice.get("tone") or "practical, peer-like"),
        "vocab_allowed": list(voice.get("vocab_allowed") or [])[:12],
        "vocab_taboo": taboos,
        "language": language,
        "send_as": send_as,
        "trigger": {
            "kind": kind,
            "source": trigger.get("source") or "internal",
            "urgency": int(trigger.get("urgency", 1) or 1),
            "is_placeholder": is_placeholder,
            "facts": trigger_facts,
            "slots": slots,
        },
        "merchant_public": {
            "business_name": biz_name,
            "owner_name": owner_clean,
            "salutation": salutation,
            "locality": locality,
            "city": city,
            "established_year": identity.get("established_year"),
        },
        "active_offers": active_offers,
    }

    if send_as == "vera":
        perf = merchant.get("performance") or {}
        d7 = perf.get("delta_7d") or {}
        peer = category.get("peer_stats") or {}
        cust_agg = merchant.get("customer_aggregate") or {}
        sub = merchant.get("subscription") or {}
        reviews = merchant.get("review_themes") or []
        history = merchant.get("conversation_history") or []
        parsed_signals = _parse_signals(merchant.get("signals") or [])

        peer_comparisons: list[str] = []
        if isinstance(perf.get("ctr"), (int, float)) and isinstance(peer.get("avg_ctr"), (int, float)):
            m_ctr = round(perf["ctr"] * 100, 1)
            p_ctr = round(peer["avg_ctr"] * 100, 1)
            diff = round(m_ctr - p_ctr, 1)
            if abs(diff) >= 0.2:
                rel = "below" if diff < 0 else "above"
                peer_comparisons.append(
                    f"CTR {m_ctr:.1f}% is {rel} peer median {p_ctr:.1f}% ({abs(diff):.1f} pts {rel})"
                )
        if isinstance(perf.get("views"), (int, float)) and isinstance(peer.get("avg_views_30d"), (int, float)):
            rel = "above" if perf["views"] >= peer["avg_views_30d"] else "below"
            peer_comparisons.append(
                f"30d views {perf['views']:,} vs peer avg {peer['avg_views_30d']:,} ({rel})"
            )
        if isinstance(perf.get("calls"), (int, float)) and isinstance(peer.get("avg_calls_30d"), (int, float)):
            rel = "above" if perf["calls"] >= peer["avg_calls_30d"] else "below"
            peer_comparisons.append(
                f"30d calls {perf['calls']} vs peer avg {peer['avg_calls_30d']} ({rel})"
            )

        last_turn = None
        if history:
            lt = history[-1]
            last_turn = {
                "from": lt.get("from"),
                "engagement": lt.get("engagement"),
                "excerpt": (lt.get("body") or "")[:180],
            }

        fact_sheet["merchant_private"] = {
            "verified": identity.get("verified"),
            "subscription": {
                "status": sub.get("status"),
                "plan": sub.get("plan"),
                "days_remaining": sub.get("days_remaining"),
                "days_since_expiry": sub.get("days_since_expiry"),
            },
            "performance": {
                "window_days": perf.get("window_days", 30),
                "views": perf.get("views"),
                "calls": perf.get("calls"),
                "directions": perf.get("directions"),
                "ctr_pct": _fmt_pct(perf.get("ctr")),
                "leads": perf.get("leads"),
                "views_delta_7d_pct": _fmt_pct(d7.get("views_pct"), signed=True),
                "calls_delta_7d_pct": _fmt_pct(d7.get("calls_pct"), signed=True),
                "ctr_delta_7d_pct": _fmt_pct(d7.get("ctr_pct"), signed=True),
            },
            "peer_stats": {
                "scope": peer.get("scope"),
                "avg_rating": peer.get("avg_rating"),
                "avg_review_count": peer.get("avg_review_count"),
                "avg_views_30d": peer.get("avg_views_30d"),
                "avg_calls_30d": peer.get("avg_calls_30d"),
                "avg_ctr_pct": _fmt_pct(peer.get("avg_ctr")),
                "avg_post_freq_days": peer.get("avg_post_freq_days"),
                "retention_6mo_pct": _fmt_pct(peer.get("retention_6mo_pct")),
                "retention_3mo_pct": _fmt_pct(peer.get("retention_3mo_pct")),
                "retention_30d_pct": _fmt_pct(peer.get("retention_30d_pct")),
                "monthly_churn_pct": _fmt_pct(peer.get("monthly_churn_pct")),
                "trial_to_paid_pct": _fmt_pct(peer.get("trial_to_paid_pct")),
            },
            "peer_comparisons": peer_comparisons,
            "customer_aggregate": dict(cust_agg),
            "review_themes": [
                {
                    "theme": r.get("theme"),
                    "sentiment": r.get("sentiment"),
                    "occurrences_30d": r.get("occurrences_30d"),
                    "common_quote": r.get("common_quote"),
                }
                for r in reviews
            ],
            "signals_plain": [p["fact"] for p in parsed_signals],
            "signal_details": parsed_signals,
            "last_conversation_turn": last_turn,
            "expired_offers_not_live": expired_offers,
            "catalog_offer_suggestions_not_live": [
                o for o in catalog_offers
                if "%" not in str(o.get("title", ""))
            ][:4],
        }
        fact_sheet["resolved_digest_item"] = digest_item
        # Compact prompt: omit large category-level lists when irrelevant to this trigger kind.
        if kind in ("research_digest", "regulation_change", "supply_alert", "cde_opportunity", "category_seasonal"):
            fact_sheet["seasonal_beats"] = list(category.get("seasonal_beats") or [])[:2]
            fact_sheet["trend_signals"] = list(category.get("trend_signals") or [])[:2]
            fact_sheet["patient_content_titles"] = [
                {"id": pc.get("id"), "title": pc.get("title")}
                for pc in (category.get("patient_content_library") or [])[:2]
            ]
        elif kind in ("festival_upcoming", "seasonal_perf_dip", "ipl_match_today"):
            fact_sheet["seasonal_beats"] = list(category.get("seasonal_beats") or [])[:2]
            fact_sheet["trend_signals"] = []
            fact_sheet["patient_content_titles"] = []
        else:
            fact_sheet["seasonal_beats"] = []
            fact_sheet["trend_signals"] = []
            fact_sheet["patient_content_titles"] = []
    else:
        # Customer-facing: NEVER expose private merchant metrics!
        cid_info = (customer or {}).get("identity") or {}
        rel = (customer or {}).get("relationship") or {}
        prefs = (customer or {}).get("preferences") or {}
        consent = (customer or {}).get("consent") or {}
        cname, parent_name = clean_customer_name(cid_info.get("name"))
        fact_sheet["customer"] = {
            "name": cname,
            "parent_name": parent_name,
            "language_pref": cid_info.get("language_pref"),
            "age_band": cid_info.get("age_band"),
            "senior_citizen": bool(cid_info.get("senior_citizen")),
            "state": (customer or {}).get("state"),
            "first_visit": rel.get("first_visit"),
            "last_visit": rel.get("last_visit"),
            "visits_total": rel.get("visits_total"),
            "services_received": [s for s in (rel.get("services_received") or []) if s != "..."],
            "favourite_dish": rel.get("favourite_dish"),
            "preferred_slots": prefs.get("preferred_slots"),
            "preferred_stylist": prefs.get("preferred_stylist"),
            "training_focus": prefs.get("training_focus"),
            "health_focus": prefs.get("health_focus"),
            "wedding_date": prefs.get("wedding_date"),
            "delivery_address_saved": prefs.get("delivery_address") == "saved",
            "channel": prefs.get("channel"),
            "consent_scope": list(consent.get("scope") or []),
        }
        # Only non-percentage service+price active offers (or merchant's active senior/delivery offers).
        fact_sheet["catalog_offer_suggestions_not_live"] = []

    # Build traceability allow-lists for the validator.
    allowed_numbers: set[str] = {"1", "2", "3", "4", "5"}  # small structural counts (e.g. slot 1/2, 2-min read)
    _extract_numbers_from_obj(fact_sheet, allowed_numbers)

    # Also allow simple derived numbers: percentage differences, rounded counts, views-calls ratios, etc.
    if send_as == "vera":
        perf = merchant.get("performance") or {}
        peer = category.get("peer_stats") or {}
        if isinstance(perf.get("ctr"), (int, float)) and isinstance(peer.get("avg_ctr"), (int, float)):
            diff_pts = abs(perf["ctr"] * 100 - peer["avg_ctr"] * 100)
            allowed_numbers.add(f"{diff_pts:.1f}".rstrip("0").rstrip("."))
            allowed_numbers.add(str(int(round(diff_pts))))
        # Milestone remaining = milestone_value - value_now
        mv = payload.get("milestone_value")
        vn = payload.get("value_now")
        if isinstance(mv, (int, float)) and isinstance(vn, (int, float)):
            allowed_numbers.add(str(int(abs(mv - vn))))
        # Derived ratio or delta from customer aggregate (e.g., total - lapsed)
        ca = merchant.get("customer_aggregate") or {}
        if isinstance(ca.get("total_unique_ytd"), (int, float)) and isinstance(ca.get("lapsed_180d_plus"), (int, float)):
            allowed_numbers.add(str(int(ca["total_unique_ytd"] - ca["lapsed_180d_plus"])))

    # Collect known source citations for traceability.
    allowed_sources: list[str] = []
    if digest_item and digest_item.get("source"):
        allowed_sources.append(str(digest_item["source"]))
    for reg in category.get("regulatory_authorities") or []:
        allowed_sources.append(str(reg))
    for j in category.get("professional_journals") or []:
        allowed_sources.append(str(j))

    # Build internal IDs list that must never leak.
    forbidden_ids: list[str] = []
    for raw_id in (
        merchant.get("merchant_id"),
        trigger.get("id"),
        (customer or {}).get("customer_id") if customer else None,
        digest_item.get("id") if digest_item else None,
    ):
        if raw_id and isinstance(raw_id, str) and len(raw_id) >= 5:
            forbidden_ids.append(raw_id)

    fact_sheet["_meta"] = {
        "allowed_numbers": sorted(allowed_numbers),
        "allowed_sources": allowed_sources,
        "forbidden_ids": forbidden_ids,
        "suppression_key": trigger.get("suppression_key") or f"{kind}:{merchant.get('merchant_id', 'x')}:{trigger.get('id', 'x')}",
        "source_citation": (digest_item or {}).get("source", ""),
    }

    return fact_sheet
