"""Standalone Safety & Vision Guardrail microservice for Docker Compose."""
from __future__ import annotations

from fastapi import FastAPI, File, UploadFile
from pydantic import BaseModel
from services.safety_service.guardrails import check_chemical_and_dose_safety
from services.vision_service.analyzer import analyze_leaf_image

app = FastAPI(title="KisanVaani Safety & Vision Service")


class ChemCheckRequest(BaseModel):
    question: str
    crop: str | None = None


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/safety/check")
def safety_check(req: ChemCheckRequest):
    return check_chemical_and_dose_safety(req.question, req.crop)


@app.post("/vision/analyze")
async def vision_analyze(file: UploadFile = File(...)):
    return analyze_leaf_image(await file.read(), filename=file.filename or "leaf.jpg")
