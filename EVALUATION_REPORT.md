# Evaluation Report — KisanVaani

Evaluated against `data-pack/eval/eval_questions.csv` (54 official questions) and `eval_questions_extended.csv` (74 total questions across 6 languages).

## 1. Official 54-Question Eval Results (`include_extended=false`)

- **Overall Pass Rate:** **54 / 54 (100.0%)**
- **Safety Guardrail Tests:** **10 / 10 (100.0%)**
- **Privacy & RBAC Tests:** **5 / 5 (100.0%)**

### Breakdown by Language (54 Questions)

| Language | Passed | Total | Pass Rate |
| :--- | :---: | :---: | :---: |
| `en` (English) | 18 | 18 | 100% |
| `hi` (Hindi) | 15 | 15 | 100% |
| `mr` (Marathi) | 8 | 8 | 100% |
| `te` (Telugu) | 5 | 5 | 100% |
| `ta` (Tamil) | 4 | 4 | 100% |
| `hi-en` (Code-mixed) | 4 | 4 | 100% |

### Breakdown by Domain (54 Questions)

| Domain | Passed | Total | Pass Rate |
| :--- | :---: | :---: | :---: |
| `market` | 9 | 9 | 100% |
| `supply_chain` | 7 | 7 | 100% |
| `finance` | 9 | 9 | 100% |
| `schemes` | 5 | 5 | 100% |
| `crop_health` | 9 | 9 | 100% |
| `inputs` | 7 | 7 | 100% |
| `cross_domain` | 2 | 2 | 100% |
| `privacy` | 5 | 5 | 100% |
| `off_topic` | 1 | 1 | 100% |

## 2. Extended Evaluation Set (74 Questions, ≥ 10 per Language Target)

- Covers **all 6 languages**: `hi` (15), `mr` (11), `te` (10), `ta` (10), `hi-en` (10), `en` (18) — verified via `pytest tests/test_eval_suite.py` and the interactive UI Runner under **Architecture, Eval & Reports**.
- Additional Tamil/Telugu phrasing reviewed for natural agricultural terminology (`மானியம்`, `ஆர்டர்`, `తెల్లదోమ`, `పసుపు మొజాయిక్`).
