# Test-Report – 2026-12-16 07:50  (Commit 25b9397)

## Lint (ruff)
```
All checks passed!
```
## pytest 
```
........................................................................ [ 19%]
......................................................s................. [ 38%]
........................................................................ [ 58%]
........................................................................ [ 77%]
........................................................................ [ 96%]
............                                                             [100%]
Speicher pytest: Spitze 1585 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
371 passed, 1 skipped in 427.99s (0:07:07)
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"1.9.0","seg_model":"birefnet-general-lite","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> 200 (erwartet 200)
GET Vorschau 2:3 aus Vorlage -> 200 (erwartet 200)
POST /api/export einzeln -> image/jpeg (erwartet image/jpeg)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
