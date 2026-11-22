# Uruchomienie lokalne NYC311

Środowisko: Windows, Python 3.12 w `.venv`, natywne MongoDB na
`mongodb://127.0.0.1:27017`, baza **nyc311_forecasting**. Lokalny `.env`
ustawia bazę oraz trwałe katalogi modeli i raportów poza repozytorium:
`C:/Users/pporzuczek/AppData/Local/nyc311/models` i `.../runs`.
Plik `.env` oraz dane są wyłączone z Git.

Pierwszy przebieg korzysta z `config/local_bootstrap.json`: jeden pełny odczyt
dnia mającego co najmniej dwa dni, 28 dni minimalnego treningu, dwie siedmiodniowe
części walidacji, siedem późniejszych dni holdoutu, refit co siedem dni.
Wszystkie 36 grup pozostają włączone. Limit pojedynczego kandydata to 600 sekund,
CPU_THREADS=2. Konfiguracja domyślna nadal wymaga dwóch odczytów oddzielonych
12 godzinami i dłuższej historii. Pierwszy odczyt nie potwierdza stabilności
źródła; dostępne teraz dane historyczne są rekonstrukcją retrospektywną.

Z katalogu projektu, po bootstrapie opisanym w README:

```powershell
Get-Service MongoDB
.\.venv\Scripts\python.exe main_healthcheck.py --write --probe-api
.\scripts\run_local.ps1 -RunId nyc311-real-20261122 -StartDate 2026-09-26 -EndDate 2026-11-20

# Wznowienie lub sprawdzenie idempotencji ukończonego przebiegu:
.\scripts\run_local.ps1 -RunId nyc311-real-20261122 -StartDate 2026-09-26 -EndDate 2026-11-20 -Resume
```

Skrypt przerywa przy niepowodzeniu etapu. Przy nowym imporcie użyj nowego RunId
i aktualnych dat. Powtórzenie z `-Resume` zachowuje zamrożone daty i snapshot.
Do codziennej aktualizacji służy `main_fetch.py`, następnie te same etapy
transform/prediction/evaluate z identyczną konfiguracją i nowym RunId.

Poszczególne etapy tego przebiegu:

```powershell
.\.venv\Scripts\python.exe main_fetch_period.py --config config/local_bootstrap.json --start-date 2026-09-26 --end-date 2026-11-20 --run-id nyc311-real-20261122
.\.venv\Scripts\python.exe main_transform.py --config config/local_bootstrap.json --run-id nyc311-real-20261122 --input-manifest nyc311-real-20261122:ingestion
.\.venv\Scripts\python.exe main_prediction.py --config config/local_bootstrap.json --run-id nyc311-real-20261122 --input-manifest nyc311-real-20261122:dataset --training-policy auto
.\.venv\Scripts\python.exe main_evaluate.py --config config/local_bootstrap.json --forecast-run-id nyc311-real-20261122
```

Po uzyskaniu rzeczywistych, dojrzałych etykiet na dzień prognozy ponownie
uruchom evaluate. Wcześniej wynik `no_mature_labels` jest prawidłowy.
Metryki z historycznego holdoutu są osobno w dokumencie `models.holdout_result`.
