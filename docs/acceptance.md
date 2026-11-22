# Kontrole akceptacyjne

| Obszar | Wykonywane testy |
|---|---|
| Paginacja, granice dnia, typ klucza, retry/429/5xx | test_api.py |
| Historia A→B→A, zastąpienie pól, kwarantanna, stale observation | test_storage.py |
| Journal i częściowy bulk, crash na każdej granicy, fencing | test_storage.py, test_runtime_contracts.py |
| Snapshot, bilans, braki vs zera, korekty dnia, DST, dojrzałość | test_data_time.py |
| Przyczynowość cech, okna przy cutoff, święta | test_data_time.py, test_models.py |
| CatBoost Poisson: średnia/log-link, kategorie, zera, roundtrip, deterministyczność | test_models.py |
| Całkowite prognozy, .5 w górę, niepoprawne wartości, zgodne metryki | test_models.py, test_pipeline.py |
| Chronologiczna selekcja, holdout, próg baseline, krótka historia | test_models.py, test_reuse_failures.py |
| Powtórzenie, oddzielne runy, hash artefaktu, publikacja po północy | test_reuse_failures.py |
| Wersjonowane etykiety i brak etykiet przyszłych | test_evaluation.py |
| CLI, manifesty, niepełny import blokuje dalsze etapy | test_pipeline.py, test_runtime_contracts.py |
| Native HTTP fixture → Mongo → 3 kandydatów → całkowita prognoza | test_pipeline.py |
| Ochrona bazy aplikacji, własny mongod i workspace | test_pipeline.py, test_restart.py |

Dokładne wyniki wykonania są w verification.md i raporcie JUnit. Testy nie są
dowodem przewagi CatBoost na danych rzeczywistych; to sprawdza osobny real_run.md.
