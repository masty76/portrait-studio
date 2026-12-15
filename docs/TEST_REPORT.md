# Test-Report – 2026-12-15 11:48  (Commit 7fb5ef7)

## Lint (ruff)
```
All checks passed!
```
## pytest 
```
........................................................................ [ 19%]
................................................s....................... [ 39%]
........................................................................ [ 59%]
........................................................................ [ 79%]
........................................................................ [ 99%]
.                                                                        [100%]
Speicher pytest: Spitze 1559 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
360 passed, 1 skipped in 393.28s (0:06:33)
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"1.7.0","seg_model":"birefnet-general-lite","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> übersprungen (nur 6822 MB frei, 8-GB-Grenze)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
