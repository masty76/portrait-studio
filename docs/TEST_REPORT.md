# Test-Report – 2026-12-14 07:49  (Commit e464497)

## Lint (ruff)
```
All checks passed!
```
## pytest 
```
........................................................................ [ 20%]
................................................s....................... [ 40%]
........................................................................ [ 61%]
........................................................................ [ 81%]
..................................................................       [100%]
Speicher pytest: Spitze 1563 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
353 passed, 1 skipped in 372.62s (0:06:12)
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"1.4.1","seg_model":"birefnet-general-lite","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> übersprungen (nur 5604 MB frei, 8-GB-Grenze)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
