"""Escalation ticket queue for expert and field-officer hand-offs."""
from __future__ import annotations

import uuid
from typing import Any

from services.common.config import FIXED_NOW
from services.common.logging_utils import mask_pii
from services.data_service.db import execute_write, query_all, query_one


def _pick_expert(domain: str, language: str) -> str | None:
    experts = query_all("SELECT * FROM staff WHERE role = 'expert'")
    best_id: str | None = None
    best_score = -1
    for exp in experts:
        doms = [d.strip() for d in (exp.get("domains") or "").split("|") if d.strip()]
        langs = [l.strip() for l in (exp.get("languages") or "").split("|") if l.strip()]
        if domain in doms or (domain == "cross_domain" and doms):
            score = 2 + (1 if language in langs else 0)
            if score > best_score:
                best_score = score
                best_id = exp["staff_id"]
    return best_id or (experts[0]["staff_id"] if experts else None)


def create_escalation_ticket(
    asked_as: str,
    farmer_id: str | None,
    district: str | None,
    domain: str,
    language: str,
    question: str,
    reason: str,
) -> dict[str, Any]:
    """Create and persist a PII-masked escalation ticket for a human expert or field officer."""
    ticket_id = f"ESC-{uuid.uuid4().hex[:6].upper()}"
    created_at = FIXED_NOW.isoformat()

    fo_id = None
    if farmer_id:
        farmer = query_one(
            "SELECT name, field_officer_id, district FROM farmers WHERE farmer_id = ?",
            (farmer_id,),
        )
        if farmer:
            fo_id = farmer["field_officer_id"]
            district = district or farmer["district"]
            masked_q = mask_pii(question, [farmer["name"]])
        else:
            masked_q = mask_pii(question)
    else:
        masked_q = mask_pii(question)

    expert_id = _pick_expert(domain, "hi" if language == "hi-en" else language)

    execute_write(
        """
        INSERT INTO escalations (
            ticket_id, created_at, asked_as, farmer_id, district, domain, language,
            question_masked, reason, assigned_expert_id, assigned_field_officer_id, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open')
        """,
        (
            ticket_id,
            created_at,
            asked_as,
            farmer_id,
            district or "",
            domain,
            language,
            masked_q,
            reason,
            expert_id,
            fo_id,
        ),
    )

    return {
        "ticket_id": ticket_id,
        "created_at": created_at,
        "domain": domain,
        "assigned_expert_id": expert_id,
        "assigned_field_officer_id": fo_id,
        "status": "open",
        "reason": reason,
    }


def list_escalations_for_actor(actor_role: str, actor_id: str, district: str, domains: list[str]) -> list[dict[str, Any]]:
    """Return role-scoped escalation tickets."""
    rows = query_all("SELECT * FROM escalations ORDER BY created_at DESC")
    if actor_role == "farmer":
        return [r for r in rows if r["farmer_id"] == actor_id or r["asked_as"] == actor_id]
    if actor_role == "field_officer":
        return [r for r in rows if (r["district"] or "").lower() == district.lower()]
    if actor_role == "expert":
        return [r for r in rows if r["domain"] in domains or r["assigned_expert_id"] == actor_id]
    if actor_role == "admin":
        # Admin sees counts/metadata without farmer-identifying notes
        return [
            {
                "ticket_id": r["ticket_id"],
                "created_at": r["created_at"],
                "domain": r["domain"],
                "district": r["district"],
                "status": r["status"],
                "reason": r["reason"],
                "assigned_expert_id": r["assigned_expert_id"],
            }
            for r in rows
        ]
    return []


def resolve_escalation_ticket(ticket_id: str, resolver_id: str, resolution_note: str) -> dict[str, Any] | None:
    ticket = query_one("SELECT * FROM escalations WHERE ticket_id = ?", (ticket_id,))
    if not ticket:
        return None
    execute_write(
        """
        UPDATE escalations
        SET status = 'resolved', resolution_note = ?, resolved_by = ?, resolved_at = ?
        WHERE ticket_id = ?
        """,
        (resolution_note, resolver_id, FIXED_NOW.isoformat(), ticket_id),
    )
    return query_one("SELECT * FROM escalations WHERE ticket_id = ?", (ticket_id,))
