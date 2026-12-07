"""Standalone Knowledge & Vector Search microservice for Docker Compose."""
from __future__ import annotations

from fastapi import FastAPI
from services.knowledge_service.vector_store import KnowledgeVectorStore

app = FastAPI(title="KisanVaani Knowledge Service")
store = KnowledgeVectorStore()


@app.get("/health")
def health():
    return {"status": "ok", "chunks": len(store.chunks)}


@app.get("/search")
def search(q: str, top_k: int = 4, include_superseded: bool = False):
    return {"results": store.search(q, top_k=top_k, include_superseded=include_superseded)}
