"""Cross-lingual vector database (ChromaDB + multilingual glossary expansion)."""
from __future__ import annotations

import csv
import hashlib
import math
import re
from pathlib import Path
from typing import Any

import chromadb
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings

from services.common.config import DATA_PACK_DIR, VECTOR_DIR
from services.knowledge_service.ingest import KnowledgeChunk, load_all_knowledge_chunks

# Cross-lingual agricultural concept bridges (Tamil/Telugu/Marathi/Hindi/Hinglish -> canonical)
CROSS_LINGUAL_SYNONYMS: dict[str, list[str]] = {
    "तुரு": ["rust", "गेरुआ", "gerua", "tebucarb", "soybean"],
    "துரு": ["rust", "गेरुआ", "gerua", "tebucarb", "soybean"],
    "துரு நோய்": ["rust", "गेरुआ", "gerua", "tebucarb", "soybean"],
    "சோயாபீன்": ["soybean", "सोयाबीन"],
    "நெல்": ["paddy", "rice", "blast", "brown planthopper"],
    "புகையான்": ["brown planthopper", "hopper", "imidrin", "drain", "paddy"],
    "குலை நோய்": ["blast", "tebucarb", "paddy"],
    "மஞ்சள்": ["turmeric", "manjal"],
    "పత్తి": ["cotton", "patti"],
    "గులాబీ రంగు పురుగు": ["pink bollworm", "pheromone", "florimectin", "cotton"],
    "తెల్లదోమ": ["whitefly", "imidrin", "cotton"],
    "వడ్లు": ["paddy", "rice"],
    "गेरुआ": ["rust", "tebucarb", "soybean"],
    "पीला मोज़ेक": ["yellow mosaic", "whitefly", "imidrin", "soybean"],
    "चक्र भृंग": ["girdle beetle", "quinathrin", "soybean"],
    "तना मक्खी": ["stem fly", "quinathrin", "soybean"],
    "सफ़ेद मक्खी": ["whitefly", "imidrin"],
    "गुलाबी सुंडी": ["pink bollworm", "pheromone", "florimectin", "cotton"],
    "gulabi sundi": ["pink bollworm", "pheromone", "florimectin", "cotton"],
    "बोंड अळी": ["pink bollworm", "bollworm", "florimectin", "cotton"],
    "कांदा": ["onion", "kanda", "storage", "शीतगृह", "चाळ"],
    "फुलकिडे": ["thrips", "quinathrin", "onion"],
    "करपा": ["purple blotch", "blight", "hexaprozole", "onion"],
    "शीतगृह": ["cold storage", "onion", "storage"],
    "ठिबक": ["drip", "subsidy", "irrigation", "circular"],
    "ड्रिप": ["drip", "subsidy", "irrigation", "circular"],
    "ड్రిప్": ["drip", "subsidy", "irrigation", "circular"],
    "केसीसी": ["kcc", "loan", "interest", "overdue"],
    "पीक विमा": ["insurance", "claim", "survey", "pmfby"],
    "काப்பீடு": ["insurance", "claim"],
    "பயிர் காப்பீட்டு": ["insurance", "claim"],
    "फवारणी": ["spray", "spraying", "rain", "wind", "pesticide"],
    "छिड़काव": ["spray", "spraying", "rain", "wind", "pesticide"],
}


class MultilingualHashEmbeddingFunction(EmbeddingFunction[Documents]):
    """Deterministic 384-d character+word n-gram embedding for offline/portable ChromaDB."""

    DIM = 384

    def __init__(self) -> None:
        pass

    @staticmethod
    def name() -> str:
        return "multilingual-hash-384"

    def __call__(self, input: Documents) -> Embeddings:
        vectors: Embeddings = []
        for doc in input:
            vec = [0.0] * self.DIM
            norm_text = doc.lower()
            words = re.findall(r"[\w\u0900-\u0d7f]+", norm_text)
            tokens: list[str] = list(words)
            for w in words:
                if len(w) >= 3:
                    for i in range(len(w) - 2):
                        tokens.append(w[i : i + 3])
            for tok in tokens:
                h = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).hexdigest(), 16)
                idx = h % self.DIM
                sign = 1.0 if (h >> 8) & 1 else -1.0
                vec[idx] += sign
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


class KnowledgeVectorStore:
    """Version-aware multilingual knowledge index backed by ChromaDB."""

    def __init__(
        self,
        data_pack_dir: Path = DATA_PACK_DIR,
        vector_dir: Path = VECTOR_DIR,
    ) -> None:
        self.data_pack_dir = data_pack_dir
        self.vector_dir = vector_dir
        self.chunks: list[KnowledgeChunk] = load_all_knowledge_chunks(data_pack_dir)
        self.glossary_map = self._load_glossary(data_pack_dir)

        self.client = chromadb.PersistentClient(path=str(vector_dir))
        self.embed_fn = MultilingualHashEmbeddingFunction()
        self.collection = self.client.get_or_create_collection(
            name="kisanvaani_knowledge",
            embedding_function=self.embed_fn,
            metadata={"hnsw:space": "cosine"},
        )
        self._sync_index()

    def _load_glossary(self, data_pack_dir: Path) -> dict[str, str]:
        mapping: dict[str, str] = {}
        with open(
            data_pack_dir / "structured" / "glossary.csv", encoding="utf-8"
        ) as fh:
            for row in csv.DictReader(fh):
                eng = row["english"].strip()
                if row["term"].strip():
                    mapping[row["term"].strip().lower()] = eng
                if row["romanised"].strip():
                    mapping[row["romanised"].strip().lower()] = eng
        return mapping

    def _sync_index(self) -> None:
        if self.collection.count() == len(self.chunks):
            return
        if self.collection.count() > 0:
            self.client.delete_collection("kisanvaani_knowledge")
            self.collection = self.client.get_or_create_collection(
                name="kisanvaani_knowledge",
                embedding_function=self.embed_fn,
                metadata={"hnsw:space": "cosine"},
            )
        docs = []
        ids = []
        metas = []
        for c in self.chunks:
            # Enrich indexed text with glossary translations for cross-lingual matching
            extra = self._expand_query_terms(c.text)
            docs.append(f"{c.title}\n{c.section}\n{c.text}\n{extra}")
            ids.append(c.chunk_id)
            metas.append(
                {
                    "doc_id": c.doc_id,
                    "path": c.path,
                    "title": c.title,
                    "section": c.section,
                    "language": c.language,
                    "domain": c.domain,
                    "crop": c.crop,
                    "version": c.version,
                    "effective_from": c.effective_from,
                    "superseded_by": c.superseded_by,
                    "is_current": c.is_current,
                    "extraction_method": c.extraction_method,
                }
            )
        self.collection.add(ids=ids, documents=docs, metadatas=metas)

    def _expand_query_terms(self, text: str) -> str:
        low = text.lower()
        expansions: list[str] = []
        for term, eng in self.glossary_map.items():
            if term in low:
                expansions.append(eng)
        for key, syns in CROSS_LINGUAL_SYNONYMS.items():
            if key in low:
                expansions.extend(syns)
        return " ".join(dict.fromkeys(expansions))

    def search(
        self,
        query: str,
        top_k: int = 4,
        include_superseded: bool = False,
        domain: str | None = None,
    ) -> list[dict[str, Any]]:
        """Semantic + lexical hybrid search across all languages with version filtering."""
        expanded = self._expand_query_terms(query)
        enriched_query = f"{query} {expanded}".strip()

        where_filter: dict[str, Any] | None = None
        if not include_superseded:
            where_filter = {"is_current": True}

        res = self.collection.query(
            query_texts=[enriched_query],
            n_results=min(max(top_k * 3, 8), len(self.chunks)),
            where=where_filter,
        )

        # Rerank Chroma candidates with exact cross-lingual token overlap
        q_tokens = set(re.findall(r"[\w\u0900-\u0d7f]{2,}", enriched_query.lower()))
        chunk_by_id = {c.chunk_id: c for c in self.chunks}

        scored: list[tuple[float, KnowledgeChunk]] = []
        ids = (res.get("ids") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]

        for cid, dist in zip(ids, dists):
            c = chunk_by_id.get(cid)
            if not c:
                continue
            if domain and domain not in c.domain:
                # Allow cross-domain matches with small penalty
                domain_bonus = 0.0
            else:
                domain_bonus = 0.25 if domain else 0.0

            doc_text = f"{c.title} {c.section} {c.text} {self._expand_query_terms(c.text)}".lower()
            doc_tokens = set(re.findall(r"[\w\u0900-\u0d7f]{2,}", doc_text))
            overlap = len(q_tokens & doc_tokens) / max(len(q_tokens), 1)
            vec_sim = max(0.0, 1.0 - float(dist))
            score = 0.55 * vec_sim + 0.45 * overlap + domain_bonus
            scored.append((score, c))

        scored.sort(key=lambda x: x[0], reverse=True)
        results = []
        for score, c in scored[:top_k]:
            results.append(
                {
                    "chunk_id": c.chunk_id,
                    "doc_id": c.doc_id,
                    "path": c.path,
                    "title": c.title,
                    "section": c.section,
                    "text": c.text,
                    "language": c.language,
                    "domain": c.domain,
                    "crop": c.crop,
                    "version": c.version,
                    "effective_from": c.effective_from,
                    "is_current": c.is_current,
                    "superseded_by": c.superseded_by,
                    "extraction_method": c.extraction_method,
                    "score": round(score, 4),
                }
            )
        return results

    def list_documents(self) -> list[dict[str, Any]]:
        """Return document-level summary from manifest & extraction pipeline."""
        seen: dict[str, dict[str, Any]] = {}
        for c in self.chunks:
            if c.doc_id not in seen:
                seen[c.doc_id] = {
                    "doc_id": c.doc_id,
                    "path": c.path,
                    "title": c.title,
                    "language": c.language,
                    "domain": c.domain,
                    "crop": c.crop,
                    "version": c.version,
                    "effective_from": c.effective_from,
                    "supersedes": c.supersedes,
                    "superseded_by": c.superseded_by,
                    "is_current": c.is_current,
                    "extraction_method": c.extraction_method,
                    "sections": 0,
                    "ocr_preview": c.text[:400] if c.extraction_method != "pymupdf_text" else "",
                }
            seen[c.doc_id]["sections"] += 1
        return list(seen.values())
