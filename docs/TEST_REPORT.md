# Test-Report – 2026-12-30 08:04  (Commit 6a8d46f)

## Lint (ruff)
```
All checks passed!
```
## pytest 
```
........................................................................ [ 14%]
........................................................................ [ 28%]
....s................................................................... [ 42%]
........................................................................ [ 56%]
........................................................................ [ 70%]
........................................................................ [ 84%]
........................................................................ [ 98%]
..........                                                               [100%]
Speicher pytest: Spitze 1923 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
513 passed, 1 skipped in 525.80s (0:08:45)
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"1.30.0","seg_model":"birefnet-general-lite","seg_model_effective":"isnet-general-use","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> 200 (erwartet 200)
GET Vorschau 2:3 aus Vorlage -> 200 (erwartet 200)
POST /api/export einzeln -> image/jpeg (erwartet image/jpeg)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
