"""Evaluation suite tests running all 54 official questions + extended questions."""
from __future__ import annotations

from fastapi.testclient import TestClient

from gateway.app import app

client = TestClient(app)


def test_official_54_eval_questions():
    res = client.post("/api/eval/run?include_extended=false")
    assert res.status_code == 200
    data = res.json()
    failures = [r for r in data["results"] if not r["passed"]]
    assert not failures, f"Failed eval questions: {failures}"
    assert data["total"] == 54
    assert data["passed"] == 54


def test_extended_eval_questions():
    res = client.post("/api/eval/run?include_extended=true")
    assert res.status_code == 200
    data = res.json()
    failures = [r for r in data["results"] if not r["passed"]]
    assert not failures, f"Failed extended eval questions: {failures}"
    assert data["total"] >= 70
