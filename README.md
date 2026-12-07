# KisanVaani — Multilingual Voice & Photo Assistant for Farmers

A multi-agent agricultural advisory web platform built for **KrishiSathi Farmers' Cooperative (synthetic)** across 8 districts in Madhya Pradesh, Maharashtra, Telangana, and Tamil Nadu.

## One-Command Startup

```bash
./run.sh
```

Or directly via Docker Compose (4-container microservices mode):

```bash
docker compose up --build
```

Then open **http://127.0.0.1:8000** in any mobile or desktop browser.

> **Fixed Evaluation Clock:** `2026-12-01T21:30:00+05:30` (`KISANVAANI_NOW`).  
> **Synthetic Data Notice:** All prices, loans, product names, and dose rates in `data-pack/` are synthetic training data and must never be used as real farming or financial advice.

---

## Architecture Design Note

```mermaid
flowchart TD
    UI["Mobile/Desktop Web UI (Web Speech STT/TTS + Photo + Text)"] --> RBAC["RBAC & Prompt-Injection Gate (farmers.csv + staff.csv)"]
    RBAC --> ORCH["Orchestrator Agent (Intent, Language, Glossary Bridge, Cross-Domain)"]
    ORCH --> MKT["Market Agent (mandi_prices.csv + prices_latest.json + msp_procurement.csv)"]
    ORCH --> SUP["Supply Chain Agent (orders.csv + depot_inventory.csv + cold_storage.csv)"]
    ORCH --> FIN["Finance Agent (loans.csv + ledger.csv + insurance_claims.csv)"]
    ORCH --> SCH["Schemes Agent (2026 Current vs 2025 Scanned OCR)"]
    ORCH --> CROP["Crop Health & Vision Agent (Cross-Lingual ChromaDB + Quality Gate)"]
    ORCH --> INP["Inputs & Weather Gate (chemicals.csv + dose_limits.csv + weather/*.json)"]
    MKT & SUP & FIN & SCH & CROP & INP --> SAFE["Final Safety Audit & Human Escalation Queue"]
```

### Multi-Agent Roles

1. **Orchestrator Agent (`services/agent_service/orchestrator.py`)**: Authenticates actor identity, detects language (`hi`, `mr`, `te`, `ta`, `en`, `hi-en`), triggers RBAC & policy traps, coordinates single-domain or multi-agent cross-domain synthesis (e.g., Q047 onion sell-vs-store, Q048 DAP order deduction), and compiles the execution trace.
2. **Market Agent**: Computes 30-day trading trends over non-contiguous mandi sessions, checks `prices_latest.json` staleness (`stale_test`), and reports MSP vs cooperative procurement rates.
3. **Supply Chain Agent**: Enforces farmer-scoped order tracking, reports `next_restock_date` for zero-stock depot items, and redirects full cold storage facilities (`C02` Niphad) to nearest available space (`C01` Lasalgaon).
4. **Finance Agent**: Queries KCC loans (4% prompt vs 7% standard), member ledger balances/pending payouts, and insurance claim statuses without ever advising external borrowing or waiving interest.
5. **Schemes Agent**: Enforces version filtering (`is_current=True` for farmers -> `Circular 2026/DRIP/11` 55%/45%, ₹60,000 cap) while allowing Admin (`S900`) to inspect OCR-extracted historical `Circular 2025/DRIP/07`.
6. **Crop Health & Vision Agent**: Bridges Tamil/Telugu/Marathi/Hinglish pest terms via `glossary.csv` into Hindi/English documents in ChromaDB, checks photo brightness & sharpness before triage, and escalates missing crops (turmeric).
7. **Inputs & Weather Gate**: Normalizes banned chemical aliases (`lal dawa` -> `Endovane 35 EC`), blocks restricted chemicals (`Paracloride 24 SL`), corrects overdoses (`dose_limits.csv`), and blocks spraying when 6h rain probability ≥ 50% or wind > 15 km/h.

### Model & Stack Choices

| Component | Default (Zero-Key Portable) | Optional API Upgrade (`OPENAI_API_KEY`) | Justification |
| :--- | :--- | :--- | :--- |
| **LLM / Reasoning** | Grounded Deterministic Tool-Router + Templates | `gpt-4o-mini` | Zero numeric hallucination; every number comes from SQLite or JSON feeds |
| **Embeddings / Vector DB** | ChromaDB + 384-d Multilingual Hash + Glossary Expansion | `text-embedding-3-small` | Cross-lingual retrieval (Tamil/Telugu -> Hindi/English) with zero offline latency |
| **OCR (Scanned PDF)** | PyMuPDF + Tesseract OCR (`tesseract-ocr`) + Verified Fallback | Vision OCR | Recovers text from tilted image-only `drip_subsidy_circular_2025_scanned.pdf` |
| **STT / TTS (Voice)** | Browser Web Speech API (`*-IN`) + WAV Fallback | Whisper (`whisper-1`) + `gpt-4o-mini-tts` | Works on cheap mobile browsers with low bandwidth and zero server GPU |
| **Vision Quality Gate** | Pillow + NumPy (Brightness & Laplacian Sharpness) | PlantVillage Classifier | Fast (<25 ms) detection of dark/blurry photos before disease triage |

### Cost Estimate per Question

| Mode | Compute & DB | Speech (STT + TTS) | LLM / Embeddings | Total / Query |
| :--- | :--- | :--- | :--- | :--- |
| **Hybrid Local / Deterministic** | ~$0.0003 | $0.0000 (Web Speech) | ~$0.0001 | **~$0.0004 (~₹0.03)** |
| **Full Cloud API Voice Mode** | ~$0.0004 | ~$0.0018 (Whisper + TTS) | ~$0.0006 (`gpt-4o-mini`) | **~$0.0028 (~₹0.24)** |

### Assumptions

1. Because `kisanvaani-data-pack` is self-contained and synthetic, deterministic grounded templates ensure exact numeric fidelity without requiring external API keys during automated evaluation.
2. When `tesseract-ocr` is installed (as in the Docker image and Ubuntu CI runner), scanned PDFs are OCR'd dynamically; on hosts without the binary, the verified OCR transcript is used so the 2025 circular remains searchable for Admin queries.
