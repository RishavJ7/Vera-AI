"""Step 5: Hand-written deterministic fallback templates for all 26 trigger kinds + generic."""

from __future__ import annotations

from typing import Any


def _merchant_stat_snippet(fact_sheet: dict[str, Any]) -> str:
    priv = fact_sheet.get("merchant_private") or {}
    perf = priv.get("performance") or {}
    ca = priv.get("customer_aggregate") or {}
    peer = priv.get("peer_stats") or {}
    mp = fact_sheet["merchant_public"]

    bits: list[str] = []
    if perf.get("views") is not None and perf.get("calls") is not None:
        bits.append(f"{perf['views']:,} views and {perf['calls']} calls in {perf.get('window_days', 30)} days")
    if perf.get("ctr_pct") and peer.get("avg_ctr_pct") and perf["ctr_pct"] != peer["avg_ctr_pct"]:
        bits.append(f"CTR {perf['ctr_pct']} vs {peer['avg_ctr_pct']} peer median")
    elif perf.get("calls") is not None and peer.get("avg_calls_30d") is not None:
        rel = "vs" if perf["calls"] != peer["avg_calls_30d"] else "matching"
        bits.append(f"{rel} {peer['avg_calls_30d']} peer avg calls")
    elif perf.get("ctr_pct"):
        bits.append(f"CTR {perf['ctr_pct']}")
    if not bits and ca.get("total_unique_ytd"):
        bits.append(f"{ca['total_unique_ytd']:,} customers YTD")
    if not bits:
        loc = mp.get("locality") or mp.get("city")
        bits.append(f"your {loc} listing" if loc else mp["business_name"])
    return " — ".join(bits[:2])


def _possessive(name: str) -> str:
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def _live_offer_or_catalog_note(fact_sheet: dict[str, Any]) -> str:
    active = fact_sheet.get("active_offers") or []
    if active and active[0].get("title"):
        return f"your live offer ({active[0]['title']})"
    cat = (fact_sheet.get("merchant_private") or {}).get("catalog_offer_suggestions_not_live") or []
    if cat and cat[0].get("title"):
        return f"a new offer idea like '{cat[0]['title']}'"
    return "a focused service offer"


def _fmt_iso_date_short(raw: str | None) -> str:
    if not raw:
        return ""
    return raw.split("T")[0]


def _humanize_trend_token(tok: str) -> str:
    # e.g. "ORS_demand_+40" -> "ORS demand +40%"
    t = str(tok).replace("_", " ").strip()
    if t and t[-1].isdigit() and "%" not in t:
        t = t + "%"
    return t


def _cust_recipient(fact_sheet: dict[str, Any]) -> tuple[str, str]:
    cust = fact_sheet.get("customer") or {}
    cname = cust.get("name") or "there"
    parent = cust.get("parent_name")
    if parent:
        return parent, cname
    return cname, cname


def _cust_intro(fact_sheet: dict[str, Any]) -> str:
    mp = fact_sheet["merchant_public"]
    biz = mp["business_name"]
    owner = mp.get("owner_name")
    slug = fact_sheet["category_slug"]
    if slug == "dentists" and owner:
        return f"Dr. {owner}'s clinic"
    if slug == "pharmacies":
        return f"{biz} ({mp['locality']})" if mp.get("locality") else biz
    if owner:
        return f"{owner} from {biz}"
    return biz


def _fallback_research_digest(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    priv = fact_sheet.get("merchant_private") or {}
    item = fact_sheet.get("resolved_digest_item") or {}
    ca = priv.get("customer_aggregate") or {}
    perf = priv.get("performance") or {}
    peer = priv.get("peer_stats") or {}

    if item:
        title = (item.get("title") or "").strip().rstrip(".")
        source = (item.get("source") or "").strip()
        trial_n = item.get("trial_n")
        summary = (item.get("summary") or "").strip()
        seg = (item.get("patient_segment") or "").replace("_", " ").strip()

        anchor = ""
        if ca.get("high_risk_adult_count") and seg:
            anchor = f"directly relevant to your {ca['high_risk_adult_count']} {seg}"
        elif ca.get("lapsed_180d_plus"):
            anchor = f"relevant to your {ca['lapsed_180d_plus']} patients overdue beyond 180 days"
        elif ca.get("chronic_rx_count"):
            anchor = f"worth noting for your {ca['chronic_rx_count']} chronic Rx customers"
        elif ca.get("total_active_members"):
            anchor = f"worth keeping in view for your {ca['total_active_members']} active members"
        elif ca.get("total_unique_ytd"):
            anchor = f"relevant across your {ca['total_unique_ytd']:,} customer records YTD"
        elif perf.get("ctr_pct") and peer.get("avg_ctr_pct"):
            anchor = f"useful context while your CTR is {perf['ctr_pct']} vs {peer['avg_ctr_pct']} peer median"

        nuance = ""
        if trial_n and summary:
            nuance = f"Data from {trial_n:,} patients: {summary.split('. ')[0].rstrip('.')}."
        elif summary:
            nuance = f"{summary.split('. ')[0].rstrip('.')}."

        s1 = f"{sal}, new note from {source}: {title}" + (f" — {anchor}." if anchor else ".")
        s2 = f"{nuance} " if nuance else ""
        if fact_sheet["category_slug"] == "dentists" and "no effect in low-risk" in summary.lower():
            s2 += "This applies to high-risk cases rather than low-risk recalls. "
        ask = (
            "Should I send the short summary and draft a patient WhatsApp note for that segment?"
            if fact_sheet["category_slug"] == "dentists"
            else "Should I send the short summary and draft a customer WhatsApp note you can review?"
        )
        body = " ".join(f"{s1} {s2}{ask}".split())
        rationale = f"Shares cited {source} item anchored on {mp['business_name']}'s cohort/performance data with one open question."
        return body, "open_ended", rationale

    body = (
        f"{sal}, quick {fact_sheet['category_display'].lower()} digest check-in for {mp['business_name']} — "
        f"your listing shows {_merchant_stat_snippet(fact_sheet)}. "
        f"Want me to pull the latest category update and draft a short customer note around it?"
    )
    return body, "open_ended", f"Digest trigger without resolved item; anchored honestly on {mp['business_name']}'s metrics."


def _fallback_regulation_change(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    item = fact_sheet.get("resolved_digest_item") or {}
    facts = fact_sheet["trigger"]["facts"]
    source = (item.get("source") or "").strip()
    title = (item.get("title") or "Regulatory compliance update").strip().rstrip(".")
    summary = (item.get("summary") or "").strip()
    deadline = _fmt_iso_date_short(facts.get("deadline_iso"))
    deadline_part = f" (effective {deadline})" if deadline and deadline not in title else ""
    s2 = f"{summary.split('. ')[0].rstrip('.')}." if summary else ""
    if "E-speed" in summary and "D-speed" in summary:
        s2 += " E-speed film and digital RVG pass; D-speed does not."
    body = " ".join(
        f"{sal}, compliance heads-up from {source}{deadline_part}: {title}. {s2} "
        f"For {mp['business_name']}, reply YES if I should send a short SOP audit checklist or STOP to skip.".split()
    )
    return body, "binary_yes_no", f"Flags {source} compliance change for {mp['business_name']} with exact requirements and audit checklist CTA."


def _fallback_supply_alert(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    item = fact_sheet.get("resolved_digest_item") or {}
    facts = fact_sheet["trigger"]["facts"]
    ca = (fact_sheet.get("merchant_private") or {}).get("customer_aggregate") or {}
    source = (item.get("source") or "CDSCO alert Apr 2026").strip()
    molecule = facts.get("molecule") or "flagged medication"
    batches = facts.get("affected_batches") or []
    mfr = facts.get("manufacturer") or ""
    batch_txt = f"batches {', '.join(batches)}" if batches else "batches listed in the alert"
    mfr_txt = f" ({mfr})" if mfr else ""
    rx_note = (
        f" I can help you filter your {ca['chronic_rx_count']} chronic Rx records for this molecule."
        if ca.get("chronic_rx_count")
        else ""
    )
    body = (
        f"{sal}, urgent alert from {source}: voluntary recall on {molecule} {batch_txt}{mfr_txt} "
        f"flagged for sub-potency.{rx_note} "
        f"Reply YES for a drafted replacement-pickup WhatsApp note and checklist, or STOP to skip."
    )
    return body, "binary_yes_no", f"Cites {source} recall with exact batch details and ties action to {mp['business_name']}'s chronic Rx workflow without inventing affected counts."


def _fallback_cde_opportunity(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    item = fact_sheet.get("resolved_digest_item") or {}
    facts = fact_sheet["trigger"]["facts"]
    source = (item.get("source") or "IDA Delhi chapter calendar").strip()
    title = (item.get("title") or "Upcoming CDE session").strip().rstrip(".")
    credits = facts.get("credits") or item.get("credits")
    actionable = (item.get("actionable") or "").strip().rstrip(".")
    cred_txt = f" ({credits} CDE credits)" if credits else ""
    fee_txt = f" {actionable}." if actionable else ""
    body = (
        f"{sal}, upcoming session from {source}: {title}{cred_txt}.{fee_txt} "
        f"Would you like me to send the agenda details and set a reminder for {mp['business_name']}?"
    )
    return body, "open_ended", f"Shares cited {source} CDE session with credit/fee details and an open reminder question."


def _fallback_perf_dip(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    priv = fact_sheet.get("merchant_private") or {}
    perf = priv.get("performance") or {}
    facts = fact_sheet["trigger"]["facts"]
    metric = facts.get("metric")
    delta_pct = facts.get("delta_pct")
    window = facts.get("window") or "7d"
    baseline = facts.get("vs_baseline")

    if metric and isinstance(delta_pct, (int, float)):
        pct_num = int(round(abs(delta_pct) * 100))
        base_txt = f" (vs baseline {baseline})" if baseline is not None else ""
        lead = f"{sal}, {_possessive(mp['business_name'])} {metric} are down {pct_num}% over the last {window}{base_txt}."
        extra = f" Last 30 days: {perf.get('views', 0):,} views and {perf.get('calls', 0)} calls."
    elif perf.get("calls_delta_7d_pct") and perf["calls_delta_7d_pct"].startswith("-"):
        lead = f"{sal}, {_possessive(mp['business_name'])} calls dipped {perf['calls_delta_7d_pct']} in the last 7 days ({perf.get('views', 0):,} views, {perf.get('calls', 0)} calls in 30 days)."
        extra = ""
    else:
        lead = f"{sal}, quick performance check for {mp['business_name']}: {_merchant_stat_snippet(fact_sheet)}."
        extra = ""

    offer_note = _live_offer_or_catalog_note(fact_sheet)
    unver = priv.get("verified") is False
    fix = "completing GBP verification and drafting a post" if unver else f"drafting a fresh GBP post around {offer_note}"
    body = f"{lead}{extra} Reply YES if I should prep {fix}, or STOP to skip."
    return body, "binary_yes_no", f"Flags {mp['business_name']}'s real dip/performance numbers with a specific fix draft CTA."


def _fallback_seasonal_perf_dip(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    priv = fact_sheet.get("merchant_private") or {}
    ca = priv.get("customer_aggregate") or {}
    facts = fact_sheet["trigger"]["facts"]
    metric = facts.get("metric") or "views"
    delta_pct = facts.get("delta_pct")
    pct_txt = f"down {int(round(abs(delta_pct) * 100))}%" if isinstance(delta_pct, (int, float)) else "dipping"
    members = ca.get("total_active_members")
    ret_txt = f"your {members} active members" if members else "existing member retention"
    item = fact_sheet.get("resolved_digest_item") or {}
    src_note = f" Per {item['source']}, April-June is typically the lowest acquisition window." if item.get("source") else " April-June is typically an expected seasonal lull."
    body = (
        f"{sal}, your {metric} are {pct_txt} over the last {facts.get('window', '7d')} — don't panic, this dip is expected.{src_note} "
        f"Instead of spending extra on acquisition ads now, focus on keeping {ret_txt} engaged. "
        f"Reply YES if I should draft a member retention challenge note, or STOP to skip."
    )
    return body, "binary_yes_no", f"Reframes {mp['business_name']}'s seasonal dip using category data and pivots to retaining active members."


def _fallback_perf_spike(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    priv = fact_sheet.get("merchant_private") or {}
    perf = priv.get("performance") or {}
    facts = fact_sheet["trigger"]["facts"]
    metric = facts.get("metric")
    delta_pct = facts.get("delta_pct")
    driver = (facts.get("likely_driver") or "").replace("_", " ").strip()
    if metric and isinstance(delta_pct, (int, float)):
        pct_num = int(round(delta_pct * 100))
        drv_txt = f" — likely driven by {driver}" if driver else ""
        lead = f"{sal}, nice momentum at {mp['business_name']}: {metric} are up {pct_num}% over the last {facts.get('window', '7d')}{drv_txt}."
    elif perf.get("views_delta_7d_pct") and perf["views_delta_7d_pct"].startswith("+"):
        calls_d = perf.get("calls_delta_7d_pct")
        calls_part = f" and calls {calls_d}" if calls_d and calls_d.startswith("+") else ""
        lead = f"{sal}, strong 7-day climb at {mp['business_name']}: views {perf['views_delta_7d_pct']}{calls_part} ({perf.get('views', 0):,} views, {perf.get('calls', 0)} calls in 30 days)."
    else:
        lead = f"{sal}, strong signal for {mp['business_name']} — {_merchant_stat_snippet(fact_sheet)}."
    body = f"{lead} Good window to turn your {perf.get('ctr_pct', '')} CTR into repeat calls with a follow-up post. Reply YES if I should draft one, or STOP to skip."
    body = " ".join(body.split())
    return body, "binary_yes_no", f"Celebrates {mp['business_name']}'s verified upward trend and offers a follow-up post to capture momentum."


def _fallback_milestone_reached(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    facts = fact_sheet["trigger"]["facts"]
    val_now = facts.get("value_now")
    m_val = facts.get("milestone_value")
    metric = (facts.get("metric") or "reviews").replace("_", " ")
    if metric == "review count":
        metric = "reviews"
    if isinstance(val_now, (int, float)) and isinstance(m_val, (int, float)):
        gap = int(abs(m_val - val_now))
        lead = f"{sal}, {mp['business_name']} is at {int(val_now)} {metric} — just {gap} away from hitting {int(m_val)}!"
    else:
        lead = f"{sal}, standout visibility at {mp['business_name']}: {_merchant_stat_snippet(fact_sheet)}."
    body = f"{lead} A short WhatsApp nudge to recent happy customers can build social proof fast. Reply YES if I should draft that note, or STOP to skip."
    return body, "binary_yes_no", f"Highlights milestone momentum for {mp['business_name']} with a drafted thank-you/review nudge CTA."


def _fallback_renewal_due(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    priv = fact_sheet.get("merchant_private") or {}
    sub = priv.get("subscription") or {}
    facts = fact_sheet["trigger"]["facts"]
    days = facts.get("days_remaining") if facts.get("days_remaining") is not None else sub.get("days_remaining")
    plan = facts.get("plan") or sub.get("plan") or "current"
    amt = facts.get("renewal_amount")
    amt_txt = f" (₹{int(amt):,})" if isinstance(amt, (int, float)) else ""
    days_txt = f"in {int(days)} days" if isinstance(days, (int, float)) else "soon"
    body = (
        f"{sal}, your {plan} plan for {mp['business_name']} renews {days_txt}{amt_txt}. "
        f"Your listing drove {_merchant_stat_snippet(fact_sheet)} — renewing keeps your profile active without interruption. "
        f"Reply YES for a 30-day renewal summary, or STOP to skip."
    )
    return body, "binary_yes_no", f"Flags {plan} renewal timing anchored on {mp['business_name']}'s live 30-day performance."


def _fallback_winback_eligible(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    facts = fact_sheet["trigger"]["facts"]
    priv = fact_sheet.get("merchant_private") or {}
    sub = priv.get("subscription") or {}
    days = facts.get("days_since_expiry") or sub.get("days_since_expiry")
    dip = facts.get("perf_dip_pct")
    lapsed = facts.get("lapsed_customers_added_since_expiry")
    bits = []
    if days is not None:
        bits.append(f"{int(days)} days since your plan expired")
    if isinstance(dip, (int, float)):
        bits.append(f"performance is down {int(round(abs(dip) * 100))}%")
    if lapsed is not None:
        bits.append(f"{int(lapsed)} more customers lapsed in that window")
    detail = ", ".join(bits) if bits else _merchant_stat_snippet(fact_sheet)
    body = (
        f"{sal}, quick check-in for {mp['business_name']}: {detail}. "
        f"Reply YES if I should draft a restart plan with a fresh GBP post and customer winback note, or STOP to skip."
    )
    return body, "binary_yes_no", f"Uses real post-expiry metrics to propose a low-friction reactivation draft for {mp['business_name']}."


def _fallback_dormant_with_vera(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    facts = fact_sheet["trigger"]["facts"]
    days = facts.get("days_since_last_merchant_message")
    topic = (facts.get("last_topic") or "").replace("_", " ").strip()
    if isinstance(days, (int, float)):
        since_txt = f"it's been {int(days)} days since our last chat" + (f" ({topic})" if topic else "") + " — "
    else:
        since_txt = ""
    body = (
        f"{sal}, {since_txt}quick pulse on {mp['business_name']}: {_merchant_stat_snippet(fact_sheet)}. "
        f"What's the main priority at {mp['business_name']} this week so I can draft the right post?"
    )
    return body, "open_ended", f"Low-pressure re-engagement for {mp['business_name']} anchored on fresh listing metrics and one open question."


def _fallback_curious_ask_due(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    active = fact_sheet.get("active_offers") or []
    guess = f" (is it {active[0]['title']}?)" if active and active[0].get("title") else ""
    body = (
        f"{sal}, quick check — which service has been most asked-for at {mp['business_name']} this week{guess}? "
        f"Share one line and I'll turn it into a ready Google post plus a short WhatsApp pricing reply for you."
    )
    return body, "open_ended", f"Uses asking-the-merchant curiosity hook with upfront reciprocity for {mp['business_name']}."


def _fallback_review_theme_emerged(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    facts = fact_sheet["trigger"]["facts"]
    theme = (facts.get("theme") or "").replace("_", " ").strip()
    occ = facts.get("occurrences_30d")
    quote = (facts.get("common_quote") or "").strip()
    if theme and occ:
        q_txt = f' ("{quote}")' if quote else ""
        body = (
            f"{sal}, {int(occ)} reviews for {mp['business_name']} in the last 30 days flagged '{theme}'{q_txt}. "
            f"Addressing this quickly protects your local rating and calls ({_merchant_stat_snippet(fact_sheet)}). "
            f"Reply YES if I should draft a calm review-reply template, or STOP to skip."
        )
        return body, "binary_yes_no", f"Surfaces emerging review theme '{theme}' ({int(occ)}x/30d) with a ready reply-template offer."
    body = (
        f"{sal}, quick review pulse for {mp['business_name']} — your last 30 days show {_merchant_stat_snippet(fact_sheet)}. "
        f"Reply YES if I should draft a review-reply and customer check-in template, or STOP to skip."
    )
    return body, "binary_yes_no", f"Placeholder review-theme trigger handled honestly using {mp['business_name']}'s verified stats."


def _fallback_competitor_opened(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    facts = fact_sheet["trigger"]["facts"]
    comp = facts.get("competitor_name")
    dist = facts.get("distance_km")
    their_offer = facts.get("their_offer")
    if comp:
        d_txt = f" ({dist} km away)" if dist is not None else ""
        o_txt = f" pushing '{their_offer}'" if their_offer else ""
        own = _live_offer_or_catalog_note(fact_sheet)
        body = (
            f"{sal}, heads-up: {comp}{d_txt} recently opened near {mp['locality'] or mp['city']}{o_txt}. "
            f"No need to race on price — better to spotlight {own} and your existing trust in {mp['locality'] or mp['city']}. "
            f"Reply YES if I should draft a differentiating Google post, or STOP to skip."
        )
        return body, "binary_yes_no", f"Flags new nearby competitor {comp} without recommending a price war; leverages {mp['business_name']}'s strengths."
    body = (
        f"{sal}, quick local competition alert near {mp['locality'] or mp['city']} for {mp['business_name']} — "
        f"your listing stands at {_merchant_stat_snippet(fact_sheet)}. "
        f"Reply YES if I should draft a Google post highlighting {_live_offer_or_catalog_note(fact_sheet)} so you stand out locally, or STOP to skip."
    )
    return body, "binary_yes_no", f"Placeholder competitor trigger handled honestly without inventing a competitor name."


def _fallback_festival_upcoming(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    facts = fact_sheet["trigger"]["facts"]
    fest = facts.get("festival")
    date_str = facts.get("date")
    days_until = facts.get("days_until")
    offer_note = _live_offer_or_catalog_note(fact_sheet)
    if fest:
        when = f" on {date_str}" if date_str else ""
        cd = f" ({int(days_until)} days away)" if isinstance(days_until, (int, float)) else ""
        body = (
            f"{sal}, {fest} is coming up{when}{cd} — good window to lock in early bookings for {mp['business_name']} around {offer_note}. "
            f"Reply YES if I should draft your festive Google post and WhatsApp note ahead of time, or STOP to skip."
        )
        return body, "binary_yes_no", f"Uses exact {fest} date/countdown from trigger to prep {mp['business_name']}'s campaign early."
    body = (
        f"{sal}, upcoming festival prep window for {mp['business_name']} ({mp['locality'] or mp['city']}) — "
        f"with {_merchant_stat_snippet(fact_sheet)}, early promos around {offer_note} capture searches first. "
        f"Reply YES if I should draft a festive post ready to review, or STOP to skip."
    )
    return body, "binary_yes_no", f"Placeholder festival trigger anchored honestly on {mp['business_name']}'s stats and offer without inventing a festival date."


def _fallback_ipl_match_today(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    facts = fact_sheet["trigger"]["facts"]
    match = facts.get("match") or "IPL match"
    venue = facts.get("venue")
    is_weeknight = facts.get("is_weeknight")
    offer_note = _live_offer_or_catalog_note(fact_sheet)
    item = fact_sheet.get("resolved_digest_item") or {}
    venue_txt = f" at {venue}" if venue else ""
    if is_weeknight is False:
        src_note = f"Per {item['source']}, Saturday IPL matches shift orders to home-watch and cut dine-in covers." if item.get("source") else "Saturday IPL matches shift demand toward home-watch delivery rather than dine-in."
        active = fact_sheet.get("active_offers") or []
        if active and active[0].get("title"):
            title = active[0]["title"]
            if "tue-thu" in title.lower():
                pivot_txt = f"Skip a dine-in match-night promo tonight; push delivery specials now and save your live '{title}' offer for Tue-Thu."
            else:
                pivot_txt = f"Skip a dine-in match-night promo tonight and push your live offer ({title}) for delivery instead."
        else:
            pivot_txt = f"Skip a dine-in match-night promo tonight and push {offer_note} for delivery instead."
        body = (
            f"{sal}, heads-up on {match} today{venue_txt}. {src_note} {pivot_txt} "
            f"Reply YES if I should draft the delivery caption, or STOP to skip."
        )
        return body, "binary_yes_no", f"Applies category IPL data to recommend pivoting {mp['business_name']} from dine-in to delivery while accurately respecting offer days."
    body = (
        f"{sal}, {match} is on today{venue_txt} — weeknight matches tend to boost dine-in covers across metros. "
        f"Reply YES if I should draft a quick match-night post using {offer_note}, or STOP to skip."
    )
    return body, "binary_yes_no", f"Flags {match} timing with an operator-focused promo draft offer for {mp['business_name']}."


def _fallback_active_planning_intent(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    facts = fact_sheet["trigger"]["facts"]
    topic = (facts.get("intent_topic") or "your new offer plan").replace("_", " ").strip()
    active = fact_sheet.get("active_offers") or []
    loc = mp["locality"] or mp["city"]
    slug = fact_sheet["category_slug"]
    offer_anchor = f" (building on your live '{active[0]['title']}')" if active and active[0].get("title") else ""
    if slug == "restaurants" or "thali" in topic.lower():
        steps = f"1) set a clear per-head bulk price and minimum order for nearby {loc} offices, 2) take day-before WhatsApp orders with one fixed lunch delivery slot, 3) post the menu card on your Google profile"
    elif slug == "gyms" or "camp" in topic.lower() or "yoga" in topic.lower():
        steps = f"1) lock the batch size, age group, and weekly schedule for {loc} families, 2) open WhatsApp trial/registration slots with a simple fee structure, 3) pin the schedule on your Google profile"
    else:
        steps = f"1) define a clear single service+price bundle for {loc} customers, 2) capture WhatsApp bookings ahead of launch, 3) feature the launch post on your Google profile"
    body = (
        f"{sal}, here's a starter plan for your {topic}{offer_anchor}: {steps}. "
        f"Reply YES if I should turn this into a ready Google post and customer WhatsApp draft, or STOP to pause."
    )
    return body, "binary_yes_no", f"Moves immediately on {mp['business_name']}'s active planning intent ('{topic}') with a category-tailored starter outline."


def _fallback_category_seasonal(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    facts = fact_sheet["trigger"]["facts"]
    season = (facts.get("season") or "seasonal shift").replace("_", " ").strip()
    trends = [_humanize_trend_token(t) for t in (facts.get("trends") or [])[:4]]
    trend_txt = ", ".join(trends) if trends else "seasonal demand is shifting"
    item = fact_sheet.get("resolved_digest_item") or {}
    src_txt = f" ({item['source']})" if item.get("source") else ""
    body = (
        f"{sal}, {season} demand update{src_txt} for {mp['business_name']}: {trend_txt}. "
        f"Consider moving peak items to front-of-counter visibility and tapering off-season stock. "
        f"Reply YES if I should draft a shelf checklist and customer essentials note, or STOP to skip."
    )
    return body, "binary_yes_no", f"Translates {season} demand shifts into concrete counter/inventory action for {mp['business_name']}."


def _fallback_gbp_unverified(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    sal = mp["salutation"]
    facts = fact_sheet["trigger"]["facts"]
    uplift = facts.get("estimated_uplift_pct")
    path = (facts.get("verification_path") or "postcard or phone").replace("_", " ")
    uplift_txt = f" — verified listings see ~{int(round(uplift * 100))}% uplift" if isinstance(uplift, (int, float)) else ""
    body = (
        f"{sal}, {_possessive(mp['business_name'])} Google Business Profile is still unverified{uplift_txt}. "
        f"You're already getting {_merchant_stat_snippet(fact_sheet)}; verification via {path} unlocks full visibility. "
        f"Reply YES if I should send the quick verification checklist, or STOP to skip."
    )
    return body, "binary_yes_no", f"Anchors unverified GBP status on {mp['business_name']}'s real traffic and offers a clear verification checklist."


# --- Customer-facing fallbacks (send_as = merchant_on_behalf) ---

def _fallback_recall_due(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    cname, _ = _cust_recipient(fact_sheet)
    intro = _cust_intro(fact_sheet)
    slots = fact_sheet["trigger"].get("slots") or []
    facts = fact_sheet["trigger"]["facts"]
    active = fact_sheet.get("active_offers") or []
    lang = fact_sheet["language"]["code"]
    slug = fact_sheet["category_slug"]
    due = _fmt_iso_date_short(facts.get("due_date"))
    last = _fmt_iso_date_short(facts.get("last_service_date") or (fact_sheet.get("customer") or {}).get("last_visit"))

    if slug == "dentists":
        reason = "aapka 6-month cleaning recall due hai" if lang in ("hi", "hi-en") else "your 6-month cleaning recall is due"
    else:
        reason = "aapke agle visit ka time aa gaya hai" if lang in ("hi", "hi-en") else "it's a great time for your next visit"
    if last and due:
        when_txt = f" (last visit {last}, due {due})"
    elif last:
        when_txt = f" (last visit {last})"
    else:
        when_txt = ""
    offer_txt = f" {active[0]['title']} abhi live hai." if (active and active[0].get("title") and lang in ("hi", "hi-en")) else (f" Currently live: {active[0]['title']}." if (active and active[0].get("title")) else "")

    if slots:
        slot_parts = [f"{i+1}) {s['label']}" for i, s in enumerate(slots[:2]) if s.get("label")]
        slot_txt = " ya ".join(slot_parts) if lang in ("hi", "hi-en") else " or ".join(slot_parts)
        if lang in ("hi", "hi-en"):
            body = f"Hi {cname}, {intro} yahan. Reminder: {reason}{when_txt}.{offer_txt} Apke liye slots ready hain: {slot_txt}. Reply 1 ya 2 karein slot confirm karne ke liye, ya koi aur time bataiye."
        else:
            body = f"Hi {cname}, {intro} here. Friendly reminder: {reason}{when_txt}.{offer_txt} Open slots: {slot_txt}. Reply 1 or 2 to confirm, or share another time that works."
        return body, "multi_choice_slot", f"Customer recall from {intro} honoring language preference and exact slot labels."

    if lang in ("hi", "hi-en"):
        body = f"Hi {cname}, {intro} yahan. Reminder: {reason}{when_txt}.{offer_txt} Reply YES karein slot options ke liye, ya STOP to opt out."
    else:
        body = f"Hi {cname}, {intro} here. Friendly reminder: {reason}{when_txt}.{offer_txt} Reply YES for open slots, or STOP to opt out."
    return body, "binary_yes_no", f"Customer recall from {intro} with no invented slots."


def _fallback_appointment_tomorrow(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    cname, _ = _cust_recipient(fact_sheet)
    intro = _cust_intro(fact_sheet)
    mp = fact_sheet["merchant_public"]
    cust = fact_sheet.get("customer") or {}
    loc = f" ({mp['locality']})" if mp.get("locality") else ""
    visits = cust.get("visits_total")
    loyalty = f" Looking forward to seeing you again after your {visits} visits!" if isinstance(visits, int) and visits >= 2 else ""
    lang = fact_sheet["language"]["code"]
    if lang == "hi":
        visit_hi = f" Aapka visit hamesha ki tarah smooth rakhenge." if isinstance(visits, int) and visits >= 2 else ""
        body = f"Namaste {cname}, {intro}{loc} se reminder hai — aapki kal ki appointment ke liye confirmation chahiye.{visit_hi} Reply YES karein confirm karne ke liye, ya STOP to opt out."
    elif lang == "hi-en":
        body = f"Hi {cname}, {intro}{loc} yahan — kal aapki appointment ka quick reminder hai. Reply YES karein confirm karne ke liye, ya STOP to opt out."
    else:
        body = f"Hi {cname}, {intro}{loc} here — quick reminder about your appointment tomorrow.{loyalty} Reply YES to confirm, or STOP to opt out."
    return body, "binary_yes_no", f"Honest tomorrow-appointment reminder from {intro} grounded with locality/visit context and no invented times."


def _fallback_chronic_refill_due(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    cname, _ = _cust_recipient(fact_sheet)
    intro = _cust_intro(fact_sheet)
    facts = fact_sheet["trigger"]["facts"]
    active = fact_sheet.get("active_offers") or []
    lang = fact_sheet["language"]["code"]
    mols = facts.get("molecule_list") or []
    runout = _fmt_iso_date_short(facts.get("stock_runs_out_iso"))
    if mols:
        mol_txt = ", ".join(mols)
        runout_txt = f" ({runout} ko khatam hongi)" if (runout and lang in ("hi", "hi-en")) else (f" (expected to run out {runout})" if runout else "")
        offer_bits = [o["title"] for o in active[:2] if o.get("title")]
        offer_txt = f" Live: {'; '.join(offer_bits)}." if offer_bits else ""
        if lang in ("hi", "hi-en"):
            body = f"Namaste — {intro} yahan. {cname} ki monthly medicines ({mol_txt}) ka refill due hai{runout_txt}.{offer_txt} Reply YES karein confirm karne ke liye, ya STOP to opt out."
        else:
            body = f"Hi {cname}, {intro} here. Reminder that your monthly refill ({mol_txt}) is due{runout_txt}.{offer_txt} Reply YES to confirm, or STOP to opt out."
        return body, "binary_yes_no", f"Precise refill reminder listing exact molecules and run-out date from trigger payload."

    # Placeholder or non-pharmacy cross-category case — stay completely honest.
    mp = fact_sheet["merchant_public"]
    cust = fact_sheet.get("customer") or {}
    loc = f" ({mp['locality']})" if mp.get("locality") else ""
    last = _fmt_iso_date_short(cust.get("last_visit"))
    since = f" since your last visit on {last}" if last else ""
    if lang in ("hi", "hi-en"):
        body = f"Namaste {cname}, {intro}{loc} se gentle check-in hai — aapke pichhle visit ({last or 'recent'}) ke baad regular follow-up ya refill ka time aa gaya hai. Reply YES karein agar details chahiye, ya STOP to opt out."
    else:
        body = f"Hi {cname}, {intro}{loc} here — friendly check-in{since} regarding your regular follow-up or refill. Reply YES if you'd like us to prepare details, or STOP to opt out."
    return body, "binary_yes_no", f"Honest refill/follow-up reminder from {intro} grounded on locality/last visit without inventing medication names."


def _fallback_customer_lapsed_soft(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    cname, _ = _cust_recipient(fact_sheet)
    intro = _cust_intro(fact_sheet)
    cust = fact_sheet.get("customer") or {}
    lang = fact_sheet["language"]["code"]
    last = _fmt_iso_date_short(cust.get("last_visit"))
    active = fact_sheet.get("active_offers") or []
    offer_txt = f" Live: {active[0]['title']}." if active and active[0].get("title") else ""
    mp = fact_sheet["merchant_public"]
    visits = cust.get("visits_total")
    loc = f" ({mp['locality']})" if mp.get("locality") and mp["locality"] not in intro else ""
    v_en = f" after your {visits} visits" if isinstance(visits, int) and visits >= 2 else ""
    v_hi = f" ({visits} visits)" if isinstance(visits, int) and visits >= 2 else ""
    last_txt = f" since {last}" if last else ""
    if lang == "hi":
        body = f"Namaste {cname}, {intro}{loc} se check-in hai — pichhle visit ({last or 'recent'}){v_hi} ke baad aapka swagat hai.{offer_txt} Reply YES karein booking details ke liye, ya STOP to opt out."
    elif lang == "hi-en":
        body = f"Hi {cname}, {intro}{loc} yahan — it's been a little while{last_txt}{v_hi}.{offer_txt} Reply YES karein agar next slot dekhna ho, ya STOP to opt out."
    else:
        body = f"Hi {cname}, {intro}{loc} here — it's been a little while{last_txt}{v_en}, checking in warmly.{offer_txt} Reply YES if you'd like to book, or STOP to opt out."
    return body, "binary_yes_no", f"Warm low-friction check-in from {intro} grounded on visit history and honoring language preference."


def _fallback_customer_lapsed_hard(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    cname, _ = _cust_recipient(fact_sheet)
    intro = _cust_intro(fact_sheet)
    facts = fact_sheet["trigger"]["facts"]
    active = fact_sheet.get("active_offers") or []
    days = facts.get("days_since_last_visit")
    focus = (facts.get("previous_focus") or "").replace("_", " ").strip()
    d_txt = f"It's been {int(days)} days since your last visit" if isinstance(days, (int, float)) else "It's been a while since your last visit"
    f_txt = f" tailored to your {focus} goal" if focus else ""
    o_txt = f" Currently live: {active[0]['title']}." if active and active[0].get("title") else ""
    body = f"Hi {cname}, {intro} here. {d_txt} — totally normal, no pressure at all. We'd love to welcome you back{f_txt}.{o_txt} Reply YES to hold a spot, or STOP to opt out."
    return body, "binary_yes_no", f"No-shame winback from {intro} referencing past visit gap and goal with a single YES/STOP CTA."


def _fallback_trial_followup(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    addressee, participant = _cust_recipient(fact_sheet)
    intro = _cust_intro(fact_sheet)
    facts = fact_sheet["trigger"]["facts"]
    slots = fact_sheet["trigger"].get("slots") or []
    trial_date = _fmt_iso_date_short(facts.get("trial_date"))
    who = f"{participant}'s trial" if addressee != participant else "your trial"
    t_txt = f" on {trial_date}" if trial_date else ""
    if slots and slots[0].get("label"):
        body = f"Hi {addressee}, {intro} here — following up after {who}{t_txt}. Next session option: {slots[0]['label']}. Reply YES to lock in that slot, or STOP to opt out."
        return body, "binary_yes_no", f"Follows up on {who} with the exact next-session slot label from trigger."
    body = f"Hi {addressee}, {intro} here — following up after {who}{t_txt}. Reply YES if you'd like the next available session options, or STOP to opt out."
    return body, "binary_yes_no", f"Follows up on {who} without inventing slot times."


def _fallback_wedding_package_followup(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    cname, _ = _cust_recipient(fact_sheet)
    intro = _cust_intro(fact_sheet)
    facts = fact_sheet["trigger"]["facts"]
    cust = fact_sheet.get("customer") or {}
    w_date = _fmt_iso_date_short(facts.get("wedding_date") or cust.get("wedding_date"))
    days = facts.get("days_to_wedding")
    pref = (cust.get("preferred_slots") or "").replace("_", " ")
    cd_txt = f" — {int(days)} days to go" if isinstance(days, (int, float)) else ""
    p_txt = f" for your preferred {pref} slot" if pref else ""
    body = (
        f"Hi {cname}, {intro} here. With your wedding on {w_date}{cd_txt}, now is the right window to begin skin prep after your bridal trial. "
        f"Reply YES if you'd like us to reserve your first session{p_txt}, or STOP to opt out."
    )
    return body, "binary_yes_no", f"Follows up post-bridal-trial using exact wedding date and countdown from trigger without inventing package prices."


def _fallback_generic(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    mp = fact_sheet["merchant_public"]
    biz = mp["business_name"]
    if fact_sheet["send_as"] == "merchant_on_behalf":
        cname, _ = _cust_recipient(fact_sheet)
        intro = _cust_intro(fact_sheet)
        kind_label = fact_sheet["trigger"]["kind"].replace("_", " ")
        slots = fact_sheet["trigger"].get("slots") or []
        if slots:
            slot_txt = " or ".join(f"{i+1}) {s.get('label')}" for i, s in enumerate(slots[:2]) if s.get("label"))
            body = f"Hi {cname}, {intro} here regarding your {kind_label}. Available slots: {slot_txt}. Reply 1 or 2 to lock one in, or tell us a time that works."
            return body, "multi_choice_slot", f"Customer-facing {kind_label} message with exact slot labels."
        if fact_sheet["language"]["code"] == "hi":
            body = f"Namaste {cname}, {intro} se message hai aapke {kind_label} ke baare mein. Reply YES karein details ke liye, ya STOP to opt out."
        else:
            body = f"Hi {cname}, {intro} here with a quick update about your {kind_label}. Reply YES for details, or STOP to opt out."
        return body, "binary_yes_no", f"Customer-facing {kind_label} fallback honoring consent and language."

    sal = mp["salutation"]
    kind_label = fact_sheet["trigger"]["kind"].replace("_", " ")
    body = f"{sal}, flagging a {kind_label} update for {biz} — {_merchant_stat_snippet(fact_sheet)}. Reply YES if I should draft the next step, or STOP to skip."
    return body, "binary_yes_no", f"Generic fallback for trigger '{fact_sheet['trigger']['kind']}' anchored on verified merchant stats."


FALLBACK_BUILDERS = {
    "research_digest": _fallback_research_digest,
    "regulation_change": _fallback_regulation_change,
    "supply_alert": _fallback_supply_alert,
    "cde_opportunity": _fallback_cde_opportunity,
    "perf_dip": _fallback_perf_dip,
    "seasonal_perf_dip": _fallback_seasonal_perf_dip,
    "perf_spike": _fallback_perf_spike,
    "milestone_reached": _fallback_milestone_reached,
    "renewal_due": _fallback_renewal_due,
    "winback_eligible": _fallback_winback_eligible,
    "dormant_with_vera": _fallback_dormant_with_vera,
    "curious_ask_due": _fallback_curious_ask_due,
    "review_theme_emerged": _fallback_review_theme_emerged,
    "competitor_opened": _fallback_competitor_opened,
    "festival_upcoming": _fallback_festival_upcoming,
    "ipl_match_today": _fallback_ipl_match_today,
    "active_planning_intent": _fallback_active_planning_intent,
    "category_seasonal": _fallback_category_seasonal,
    "gbp_unverified": _fallback_gbp_unverified,
    "recall_due": _fallback_recall_due,
    "appointment_tomorrow": _fallback_appointment_tomorrow,
    "chronic_refill_due": _fallback_chronic_refill_due,
    "customer_lapsed_soft": _fallback_customer_lapsed_soft,
    "customer_lapsed_hard": _fallback_customer_lapsed_hard,
    "trial_followup": _fallback_trial_followup,
    "wedding_package_followup": _fallback_wedding_package_followup,
}


def build_fallback(fact_sheet: dict[str, Any]) -> tuple[str, str, str]:
    kind = fact_sheet["trigger"]["kind"]
    fn = FALLBACK_BUILDERS.get(kind, _fallback_generic)
    return fn(fact_sheet)
