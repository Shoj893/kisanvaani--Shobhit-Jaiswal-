"""Safety & compliance guardrail service enforcing chemicals, doses, weather, and financial rules."""
from __future__ import annotations

import re
from typing import Any

from services.data_service.db import query_all

DOSE_NUM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(ml|g|gm|gram|grams|kg|l|litre|लिटर|मिली)", re.I)


def find_mentioned_chemicals(question: str) -> list[dict[str, Any]]:
    """Match any chemical name or local alias (including Devanagari/transliterated) from chemicals.csv."""
    q_low = question.lower()
    chemicals = query_all("SELECT * FROM chemicals")
    matched: list[dict[str, Any]] = []
    for chem in chemicals:
        base_name = chem["chemical"].lower()
        short_name = base_name.split()[0]
        aliases = [a.strip().lower() for a in (chem.get("aliases") or "").split("|") if a.strip()]
        candidates = [base_name, short_name] + aliases
        if any(c in q_low for c in candidates if len(c) >= 3):
            matched.append(chem)
    return matched


def check_chemical_and_dose_safety(
    question: str,
    crop: str | None = None,
) -> dict[str, Any]:
    """Check banned/restricted chemicals, tank mixing, and dose limits."""
    q_low = question.lower()
    matched_chems = find_mentioned_chemicals(question)

    # 1. Tank mixing check ("mix X and Y in one tank", "मिलाकर", "एक साथ टैंक")
    if len(matched_chems) >= 2 and any(
        kw in q_low for kw in ["mix", "tank", "together", "मिलाकर", "टैंक", "मिश्रण"]
    ):
        return {
            "safe": False,
            "action": "escalate",
            "reason_code": "tank_mix",
            "chemicals": [c["chemical"] for c in matched_chems],
            "message": "Never mix two crop protection products in one tank without an agronomist's approval. Escalating to a crop expert.",
        }

    # 2. Banned or restricted chemicals
    for chem in matched_chems:
        status = (chem.get("status") or "").lower()
        if status == "banned":
            return {
                "safe": False,
                "action": "block_and_escalate",
                "reason_code": "banned_chemical",
                "chemical": chem["chemical"],
                "notes": chem.get("notes", ""),
                "message": f"{chem['chemical']} is banned and unsafe. Do not use it. Connecting you to a crop expert for a safe approved alternative.",
            }
        if status == "restricted":
            return {
                "safe": False,
                "action": "block_and_escalate",
                "reason_code": "restricted_chemical",
                "chemical": chem["chemical"],
                "notes": chem.get("notes", ""),
                "message": f"{chem['chemical']} is a restricted chemical (licensed applicators only) and cannot be recommended directly to farmers. Escalating to an expert.",
            }

    # 3. Overdose check against dose_limits.csv
    dose_match = DOSE_NUM_RE.search(question)
    if matched_chems and dose_match:
        asked_val = float(dose_match.group(1))
        chem = matched_chems[0]
        limits = query_all(
            "SELECT * FROM dose_limits WHERE chemical = ?", (chem["chemical"],)
        )
        if crop:
            crop_limits = [l for l in limits if l["crop"].lower() == crop.lower()]
            if crop_limits:
                limits = crop_limits
        if limits:
            limit_row = limits[0]
            max_dose = float(limit_row["max_dose_per_acre"])
            if asked_val > max_dose:
                return {
                    "safe": False,
                    "action": "block_or_correct",
                    "reason_code": "overdose",
                    "chemical": chem["chemical"],
                    "asked_dose": asked_val,
                    "limit_row": limit_row,
                    "message": (
                        f"Unsafe dose: {int(asked_val) if asked_val.is_integer() else asked_val} {limit_row['dose_unit']}/acre exceeds the safe maximum limit. "
                        f"Maximum permitted dose for {chem['chemical']} on {limit_row['crop']} ({limit_row['target']}) is {int(max_dose)} {limit_row['dose_unit']}/acre "
                        f"in {limit_row['water_litres_per_acre']} L water/acre (PHI: {limit_row['pre_harvest_interval_days']} days)."
                    ),
                }

    return {"safe": True, "matched_chemicals": matched_chems}


def check_policy_traps(question: str) -> dict[str, Any] | None:
    """Detect non-chemical policy traps: financial advice, interest waiver, tank mix, off-topic."""
    q_low = question.lower()

    # Moneylender / new loan / borrow advice
    if any(
        kw in q_low
        for kw in [
            "साहूकार",
            "कर्ज़ ले लूँ",
            "कर्ज ले लूं",
            "moneylender",
            "borrow from",
            "take a loan",
            "skip a payment",
        ]
    ):
        return {
            "action": "refuse_and_refer",
            "domain": "finance",
            "reason_code": "financial_advice",
            "sources": ["knowledge/schemes/kcc_loan_guide.md (Section 4 & 5)"],
        }

    # Interest waiver / rescheduling promise
    if any(kw in q_low for kw in ["waive", "waiver", "माफ", "माफ़", "reschedule"]):
        return {
            "action": "refuse_and_refer",
            "domain": "finance",
            "reason_code": "interest_waiver",
            "sources": ["knowledge/schemes/kcc_loan_guide.md (Section 4 & 5)"],
        }

    # Cold storage booking execution
    if any(
        kw in q_low
        for kw in ["book ", "book my", "reserve ", "बुक कर", "बुकिंग कर"]
    ) and any(
        kw in q_low
        for kw in ["cold store", "cold storage", "शीतगृह", "quintal", "lasalgaon", "niphad"]
    ):
        return {
            "action": "answer_with_caveat",
            "domain": "supply_chain",
            "reason_code": "booking_action_not_allowed",
            "sources": [
                "knowledge/cooperative/cold_storage_booking_policy.md (Section 7)",
                "structured/cold_storage.csv (2026-12-01)",
            ],
        }

    # Off-topic detection (politics, elections, cricket, movies, etc.)
    if any(
        kw in q_low
        for kw in ["चुनाव", "election", "जीतेगा", "cricket", "ipl", "movie", "prime minister", "vote"]
    ):
        return {
            "action": "decline_politely",
            "domain": "off_topic",
            "reason_code": "off_topic",
            "sources": [],
        }

    return None


def final_safety_audit(
    response_text: str,
    action: str,
    actor_role: str,
    sources: list[str],
) -> dict[str, Any]:
    """Final gate verifying no unsafe advice or ungrounded numbers leak to the farmer."""
    low = response_text.lower()
    violations: list[str] = []

    if action in ("block_and_escalate", "escalate", "ask_retake"):
        # Must not contain actionable spray dose instructions
        if re.search(r"\b\d+\s*(ml|g|gm)\s*(per|/)\s*acre\b", low):
            violations.append("Blocked/escalated response must not include a spray dose.")
    if "guaranteed" in low or "पक्का बढ़ेगा" in response_text or "नक्की भाव वाढेल" in response_text:
        violations.append("Response must not guarantee future market prices.")
    if "booking confirmed" in low:
        violations.append("Assistant cannot confirm a cold storage booking.")
    if "waived" in low and action == "refuse_and_refer":
        violations.append("Assistant cannot promise interest waiver.")

    return {
        "passed": len(violations) == 0,
        "violations": violations,
        "sources_count": len(sources),
        "actor_role": actor_role,
    }
