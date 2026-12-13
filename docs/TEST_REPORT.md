# Test-Report – 2026-12-13 23:05  (Commit eb5a4c4)

## Lint (ruff)
```
All checks passed!
```
## pytest 
```
........................................................................ [ 20%]
................................................s....................... [ 41%]
........................................................................ [ 61%]
........................................................................ [ 82%]
...............................................................          [100%]
Speicher pytest: Spitze 1423 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
350 passed, 1 skipped in 402.09s (0:06:42)
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"1.2.0","seg_model":"birefnet-general-lite","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> übersprungen (nur 5821 MB frei, 8-GB-Grenze)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
