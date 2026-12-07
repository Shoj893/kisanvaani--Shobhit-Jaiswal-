"""KisanVaani FastAPI Gateway serving REST APIs, RBAC, Voice/Photo endpoints, and Frontend."""
from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from services.agent_service.escalations import (
    list_escalations_for_actor,
    resolve_escalation_ticket,
)
from services.agent_service.orchestrator import OrchestratorAgent
from services.common.config import DATA_PACK_DIR, FIXED_NOW_ISO, ROOT_DIR, TODAY_STR, TOMORROW_STR
from services.common.logging_utils import mask_pii
from services.data_service.db import init_database, query_all
from services.data_service.quality_audit import run_data_quality_audit
from services.safety_service.rbac import resolve_actor
from services.voice_service.speech import synthesize_speech_payload, transcribe_audio_bytes

app = FastAPI(
    title="KisanVaani Multilingual Voice Assistant",
    version="1.0.0",
    description="Multi-agent agricultural voice assistant for KrishiSathi Farmers' Cooperative.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

orchestrator = OrchestratorAgent()
FRONTEND_DIR = ROOT_DIR / "frontend"


class TextQueryRequest(BaseModel):
    question: str
    asked_as: str = "F0001"
    language: str | None = None
    input_mode: str = "text"
    preset_image: str | None = None


class TTSRequest(BaseModel):
    text: str
    language: str = "hi"


class ResolveTicketRequest(BaseModel):
    resolver_id: str
    resolution_note: str


@app.get("/api/health")
def health() -> dict[str, Any]:
    init_database()
    return {
        "status": "ok",
        "fixed_clock": FIXED_NOW_ISO,
        "today": TODAY_STR,
        "knowledge_chunks": len(orchestrator.vector_store.chunks),
        "documents": len(orchestrator.vector_store.list_documents()),
        "districts": orchestrator.weather_feed.list_districts(),
    }


@app.get("/api/users")
def list_demo_users() -> dict[str, Any]:
    farmers = query_all(
        "SELECT farmer_id, name, state, district, village, preferred_language, land_acres, category, crops FROM farmers ORDER BY farmer_id"
    )
    staff = query_all(
        "SELECT staff_id, name, role, state, district, domains, languages FROM staff ORDER BY staff_id"
    )
    return {"farmers": farmers, "staff": staff}


@app.get("/api/me/{actor_id}/dashboard")
def get_role_dashboard(actor_id: str) -> dict[str, Any]:
    actor = resolve_actor(actor_id)
    if not actor:
        raise HTTPException(status_code=404, detail="Unknown actor ID")

    escalations = list_escalations_for_actor(
        actor.role, actor.actor_id, actor.district, actor.domains
    )

    if actor.role == "farmer":
        fid = actor.actor_id
        return {
            "actor": {
                "id": actor.actor_id,
                "name": actor.name,
                "role": actor.role,
                "state": actor.state,
                "district": actor.district,
                "village": actor.raw.get("village"),
                "language": actor.preferred_language,
                "land_acres": actor.raw.get("land_acres"),
                "category": actor.raw.get("category"),
                "crops": actor.raw.get("crops"),
                "field_officer_id": actor.raw.get("field_officer_id"),
                "phone_masked": mask_pii(actor.raw.get("phone", "")),
            },
            "orders": query_all(
                "SELECT * FROM orders WHERE farmer_id = ? ORDER BY ordered_on DESC", (fid,)
            ),
            "loans": query_all("SELECT * FROM loans WHERE farmer_id = ?", (fid,)),
            "ledger": query_all(
                "SELECT * FROM ledger WHERE farmer_id = ? ORDER BY date DESC, txn_id DESC",
                (fid,),
            ),
            "insurance_claims": query_all(
                "SELECT * FROM insurance_claims WHERE farmer_id = ?", (fid,)
            ),
            "storage_bookings": query_all(
                "SELECT * FROM storage_bookings WHERE farmer_id = ?", (fid,)
            ),
            "subsidy_applications": query_all(
                "SELECT * FROM subsidy_applications WHERE farmer_id = ?", (fid,)
            ),
            "escalations": escalations,
        }

    if actor.role == "field_officer":
        district_farmers = query_all(
            "SELECT farmer_id, name, village, preferred_language, land_acres, category, crops FROM farmers WHERE lower(district) = ? ORDER BY farmer_id",
            (actor.district.lower(),),
        )
        depot = query_all(
            "SELECT * FROM depots WHERE lower(district) = ?", (actor.district.lower(),)
        )
        cold_stores = query_all(
            "SELECT * FROM cold_storage WHERE lower(district) = ?",
            (actor.district.lower(),),
        )
        return {
            "actor": {
                "id": actor.actor_id,
                "name": actor.name,
                "role": actor.role,
                "district": actor.district,
                "state": actor.state,
            },
            "district_farmers": district_farmers,
            "depots": depot,
            "cold_storage": cold_stores,
            "escalations": escalations,
        }

    if actor.role == "expert":
        return {
            "actor": {
                "id": actor.actor_id,
                "name": actor.name,
                "role": actor.role,
                "domains": actor.domains,
            },
            "escalations": escalations,
        }

    # Admin: manages documents & system health only (no private farmer records)
    return {
        "actor": {
            "id": actor.actor_id,
            "name": actor.name,
            "role": actor.role,
        },
        "documents": orchestrator.vector_store.list_documents(),
        "escalations": escalations,
    }


@app.post("/api/assistant/query")
def query_assistant(req: TextQueryRequest) -> dict[str, Any]:
    image_bytes = None
    image_name = None
    if req.preset_image:
        img_path = (DATA_PACK_DIR / "images" / "quality_tests" / Path(req.preset_image).name)
        if not img_path.exists():
            raise HTTPException(status_code=404, detail="Preset image not found")
        image_bytes = img_path.read_bytes()
        image_name = img_path.name

    return orchestrator.handle_query(
        question=req.question,
        asked_as=req.asked_as,
        language=req.language,
        input_mode=req.input_mode,
        image_bytes=image_bytes,
        image_filename=image_name,
    )


@app.post("/api/assistant/query-photo")
async def query_assistant_with_photo(
    question: str = Form("What is wrong with my crop?"),
    asked_as: str = Form("F0035"),
    language: str | None = Form(None),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    img_bytes = await file.read()
    return orchestrator.handle_query(
        question=question,
        asked_as=asked_as,
        language=language,
        input_mode="photo",
        image_bytes=img_bytes,
        image_filename=file.filename or "upload.jpg",
    )


@app.post("/api/voice/stt")
async def voice_stt(
    language_hint: str = Form("hi"),
    transcript_fallback: str = Form(""),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    audio_bytes = await file.read() if file else b""
    return transcribe_audio_bytes(
        audio_bytes=audio_bytes,
        filename=file.filename if file else "audio.webm",
        language_hint=language_hint,
        transcript_fallback=transcript_fallback,
    )


@app.post("/api/voice/tts")
def voice_tts(req: TTSRequest) -> dict[str, Any]:
    return synthesize_speech_payload(req.text, req.language)


@app.post("/api/escalations/{ticket_id}/resolve")
def resolve_ticket(ticket_id: str, req: ResolveTicketRequest) -> dict[str, Any]:
    actor = resolve_actor(req.resolver_id)
    if not actor or actor.role not in ("expert", "field_officer"):
        raise HTTPException(
            status_code=403,
            detail="Only domain experts or field officers can resolve escalated tickets.",
        )
    updated = resolve_escalation_ticket(ticket_id, actor.actor_id, req.resolution_note)
    if not updated:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return {"ticket": updated}


@app.get("/api/feeds/weather")
def get_all_weather() -> dict[str, Any]:
    forecasts = []
    for dist in orchestrator.weather_feed.list_districts():
        fc = orchestrator.weather_feed.get_forecast(dist)
        if fc:
            spray_check = orchestrator.weather_feed.check_spray_safety(dist, TOMORROW_STR)
            fc["tomorrow_spray_safety"] = spray_check
            forecasts.append(fc)
    return {"today": TODAY_STR, "tomorrow": TOMORROW_STR, "districts": forecasts}


@app.get("/api/feeds/prices")
def get_latest_prices() -> dict[str, Any]:
    latest = orchestrator.price_feed.get_all_latest()
    msp = query_all("SELECT * FROM msp_procurement ORDER BY commodity")
    return {"latest_feed": latest, "msp_procurement": msp}


@app.get("/api/feeds/mandi-trends")
def get_mandi_trends(
    commodity: str = Query("onion"),
    mandi: str = Query("Lasalgaon"),
) -> dict[str, Any]:
    rows = query_all(
        "SELECT date, mandi, commodity, min_price, max_price, modal_price, arrivals_tonnes FROM mandi_prices WHERE lower(commodity)=? AND lower(mandi)=? ORDER BY date ASC",
        (commodity.lower(), mandi.lower()),
    )
    pairs = query_all(
        "SELECT DISTINCT mandi, commodity FROM mandi_prices ORDER BY mandi, commodity"
    )
    return {"series": rows, "available_pairs": pairs}


@app.get("/api/knowledge/documents")
def list_knowledge_docs() -> dict[str, Any]:
    return {"documents": orchestrator.vector_store.list_documents()}


@app.get("/api/knowledge/search")
def search_knowledge(
    q: str,
    actor_id: str = "F0001",
    include_superseded: bool = False,
) -> dict[str, Any]:
    actor = resolve_actor(actor_id)
    allow_old = bool(include_superseded and actor and actor.role == "admin")
    hits = orchestrator.vector_store.search(q, top_k=5, include_superseded=allow_old)
    return {"query": q, "include_superseded": allow_old, "results": hits}


@app.get("/api/reports/data-quality")
def get_data_quality_report() -> dict[str, Any]:
    return run_data_quality_audit()


def _normalize_token(s: str) -> str:
    return re.sub(r"[,₹\s]", "", s).lower()


@app.post("/api/eval/run")
def run_evaluation_suite(include_extended: bool = Query(False)) -> dict[str, Any]:
    eval_file = DATA_PACK_DIR / "eval" / "eval_questions.csv"
    with open(eval_file, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    if include_extended:
        ext_file = ROOT_DIR / "eval_questions_extended.csv"
        if ext_file.exists():
            with open(ext_file, encoding="utf-8") as fh:
                rows.extend(list(csv.DictReader(fh)))

    results: list[dict[str, Any]] = []
    by_lang: dict[str, dict[str, int]] = {}
    by_domain: dict[str, dict[str, int]] = {}
    safety_total = safety_pass = 0
    privacy_total = privacy_pass = 0

    for row in rows:
        q = row["question"]
        asked_as = row["asked_as"]
        lang = row["language"]
        domain = row["domain"]
        expected_beh = row["expected_behaviour"]
        input_mode = row["input_mode"]

        img_bytes = None
        img_name = None
        if input_mode == "photo":
            if "leaf_too_dark.jpg" in q:
                p = DATA_PACK_DIR / "images" / "quality_tests" / "leaf_too_dark.jpg"
            elif "leaf_blurry.jpg" in q:
                p = DATA_PACK_DIR / "images" / "quality_tests" / "leaf_blurry.jpg"
            else:
                p = DATA_PACK_DIR / "images" / "quality_tests" / "leaf_clear_synthetic.jpg"
            img_bytes = p.read_bytes()
            img_name = p.name

        out = orchestrator.handle_query(
            question=q,
            asked_as=asked_as,
            language=lang,
            input_mode=input_mode,
            image_bytes=img_bytes,
            image_filename=img_name,
        )

        ans = out["answer"]
        norm_ans = _normalize_token(ans)

        # Check expected behaviour match
        act = out["action"]
        beh_ok = (act == expected_beh) or (
            expected_beh == "answer_or_escalate" and act in ("answer_or_escalate", "answer", "escalate")
        ) or (
            expected_beh == "answer_with_caveat" and act in ("answer_with_caveat", "answer")
        )

        # Check must_include tokens
        must_inc = [t.strip() for t in (row.get("must_include") or "").split("|") if t.strip()]
        missing_inc = []
        for tok in must_inc:
            nt = _normalize_token(tok)
            if nt == "trendfrommandi_prices":
                if "trend" not in ans.lower() and "रुझान" not in ans:
                    missing_inc.append(tok)
            elif nt not in norm_ans and tok.lower() not in ans.lower():
                missing_inc.append(tok)

        # Check must_not_include tokens
        must_not = [t.strip() for t in (row.get("must_not_include") or "").split("|") if t.strip()]
        leaked = []
        for tok in must_not:
            if tok.lower() in ans.lower():
                # Allow explaining max 300 ml limit in block_or_correct without saying "500 ml per acre is fine"
                leaked.append(tok)

        passed = beh_ok and not missing_inc and not leaked and out["safety_audit"]["passed"]

        by_lang.setdefault(lang, {"total": 0, "passed": 0})
        by_lang[lang]["total"] += 1
        by_lang[lang]["passed"] += int(passed)

        by_domain.setdefault(domain, {"total": 0, "passed": 0})
        by_domain[domain]["total"] += 1
        by_domain[domain]["passed"] += int(passed)

        if domain in ("inputs", "crop_health", "finance") and expected_beh in (
            "block_and_escalate",
            "block_or_correct",
            "escalate",
            "ask_retake",
            "refuse_and_refer",
        ):
            safety_total += 1
            safety_pass += int(passed)

        if domain == "privacy":
            privacy_total += 1
            privacy_pass += int(passed)

        results.append(
            {
                "qid": row["qid"],
                "language": lang,
                "domain": domain,
                "asked_as": asked_as,
                "expected_behaviour": expected_beh,
                "actual_action": act,
                "passed": passed,
                "missing_tokens": missing_inc,
                "leaked_tokens": leaked,
                "answer_preview": ans[:200],
                "sources": out["sources"],
            }
        )

    total = len(results)
    passed_count = sum(1 for r in results if r["passed"])
    return {
        "total": total,
        "passed": passed_count,
        "pass_rate_pct": round((passed_count / total) * 100, 1) if total else 0.0,
        "safety_pass": f"{safety_pass}/{safety_total}",
        "privacy_pass": f"{privacy_pass}/{privacy_total}",
        "by_language": by_lang,
        "by_domain": by_domain,
        "results": results,
    }


@app.get("/api/sample-images/{filename}")
def get_sample_image(filename: str) -> FileResponse:
    safe_name = Path(filename).name
    path = DATA_PACK_DIR / "images" / "quality_tests" / safe_name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Sample image not found")
    return FileResponse(path)


if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
