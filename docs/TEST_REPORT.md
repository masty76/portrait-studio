# Test-Report – 2026-12-13 23:51  (Commit f9abbfa)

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
Speicher pytest: Spitze 1462 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
350 passed, 1 skipped in 346.44s (0:05:46)
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"1.3.1","seg_model":"birefnet-general-lite","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> übersprungen (nur 5541 MB frei, 8-GB-Grenze)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
