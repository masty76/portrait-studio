# Test-Report – 2026-12-16 20:16  (Commit 93c2468)

## Lint (ruff)
```
All checks passed!
```
## pytest 
```
........................................................................ [ 19%]
...........................................................s............ [ 38%]
........................................................................ [ 57%]
........................................................................ [ 76%]
........................................................................ [ 95%]
.................                                                        [100%]
Speicher pytest: Spitze 1491 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
376 passed, 1 skipped in 425.07s (0:07:05)
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"1.10.0","seg_model":"birefnet-general-lite","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> 200 (erwartet 200)
GET Vorschau 2:3 aus Vorlage -> 200 (erwartet 200)
POST /api/export einzeln -> image/jpeg (erwartet image/jpeg)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
