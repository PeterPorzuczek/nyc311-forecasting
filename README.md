# NYC311 — prognoza dziennej liczby zgłoszeń

Pipeline porównuje jeden wspólny **CatBoostRegressor z funkcją Poisson** dla
wszystkich dzielnic oraz kategorii z dwoma prostymi baseline'ami: ostatnim
dostępnym takim samym dniem tygodnia oraz średnią z czterech takich dni.
Brak modeli regresyjnych dopasowywanych osobno do każdej serii i brak korektora
reszt. Zwycięzca wynika z walidacji chronologicznej.

Rzeczywisty przebieg 22.11.2026 ukończony: **2 021 898 zgłoszeń z 184 dni**
(21.05–20.11). Wygrał `weekday_mean4`: MAE 38,72 wobec 44,67 dla CatBoost.
Holdout: MAE 41,70, WAPE 13,23%. Prognoza na 23.11: **12 654 zgłoszenia**, 36
całkowitych wyników w MongoDB. Szczegóły i ograniczenia: [raport](docs/real_run.md).

Zmienna docelowa: liczba różnych `unique_key` według lokalnego `created_date`,
na dzień × borough × grupa complaint_type. Domyślnie 36 grup: pięć dzielnic i
UNKNOWN, pięć wskazanych kategorii i OTHER. Źródło: [NYC311 od 2020](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9).

## Model i liczby całkowite

CatBoost otrzymuje nazwy dzielnic/kategorii bez ręcznego one-hot encodingu.
Cechy obejmują kalendarz, święta federalne wraz z dniami sąsiednimi, ostatnie
znane zliczenia, opóźnienia tygodniowe, średnie i odchylenia 7/28 dni oraz trend.
Okna kończą się na ostatnim dostępnym dniu. Nie używamy statusu, daty zamknięcia,
przyszłej rzeczywistej pogody ani etykiet późniejszych niż cutoff.

Model Poissona estymuje nieujemną średnią `expected_count`, która może być
ułamkowa. **Publikowana prognoza `y_pred` jest liczbą całkowitą**:
`floor(expected_count + 0.5)` (23,5 → 24). W bazie średnia pozostaje oddzielnym
polem technicznym; interfejs i CSV pokazują całkowite prognozy. Sumy dzielnic
oraz miasta są sumami tych samych całkowitych wierszy. MAE użyte do selekcji
liczymy na zaokrąglonych wynikach; metryki średnich zapisujemy osobno.

Domyślnie: 90 dni minimalnej historii przed walidacją, walidacja 3×14 dni, późniejszy holdout
28 dni, refit co siedem dni, minimalna przewaga CatBoost nad baseline'em 2% MAE.
Parametry są ustalone przed walidacją: 400 drzew, głębokość 6, learning_rate 0,05,
l2_leaf_reg 10, CPU_THREADS=2, seed=42. Holdout nie wybiera modelu. Porównujemy
na nim wybranego kandydata i najlepszy baseline wyłącznie informacyjnie.
Bez poprawnej walidacji CatBoost pozostaje kandydatem, nie obowiązkowym zwycięzcą.
Pierwsze dni historii budują okna cech; do uczenia CatBoost trafiają dopiero
wiersze z co najmniej 28 dostępnymi dniami wcześniejszych zliczeń.

## Windows — przygotowanie i uruchomienie

Sprawdzone środowisko: CPython 3.12.3, natywna usługa MongoDB 8.2.6, CatBoost 1.2.10.
Wszystkie wersje wraz z zależnościami pośrednimi przypięto w `requirements.lock`.

```powershell
Get-Service MongoDB
# Tylko jeżeli istniejąca usługa jest zatrzymana, z prawami administratora:
Start-Service MongoDB

$env:PYTHON_BIN = 'C:\Users\pporzuczek\AppData\Local\Programs\Python\Python312\python.exe'
.\scripts\bootstrap.ps1 -Test
Copy-Item .env.example .env
# Ustaw w .env MONGO_URI, MONGO_DB_NAME i trwałe ścieżki poza workspace.
.\.venv\Scripts\python.exe main_healthcheck.py --write --probe-api

.\scripts\run_local.ps1 -RunId nyc311-catboost-6m-20261122 -StartDate 2026-05-21 -EndDate 2026-11-20
# Kontynuacja tej samej próby po awarii albo idempotentne ponowienie:
.\scripts\run_local.ps1 -RunId nyc311-catboost-6m-20261122 -StartDate 2026-05-21 -EndDate 2026-11-20 -Resume
```

Na tym komputerze `.env` wskazuje `mongodb://127.0.0.1:27017`, bazę
**nyc311_forecasting** oraz `C:/Users/pporzuczek/AppData/Local/nyc311/models`
i `.../runs`. Nie jest wersjonowany. Skrypt nie czyści bazy automatycznie.
Daty i RunId powyżej identyfikują konkretny przebieg; nowe dane wymagają nowego ID.

`config/local_six_months.json` obejmuje 184 dni okna modelowania. W pierwszym
przebiegu przyjmuje jeden pełny odczyt dni mających co najmniej dwa dni.
`config/default.json` nadal wymaga dwóch odczytów oddzielonych 12 godzinami.
To lokalna polityka dopuszczenia danych, nie gwarancja ostateczności źródła.
Brakujące/niekompletne dni nie stają się zerami. Pełny odczyt pustego,
dopuszczonego dnia daje zero w każdej grupie.

## Poszczególne etapy

W każdym poleceniu używaj tej samej konfiguracji i tego samego RunId:

```powershell
.\.venv\Scripts\python.exe main_fetch_period.py --config config/local_six_months.json --run-id RUN --start-date 2026-05-21 --end-date 2026-11-20
.\.venv\Scripts\python.exe main_transform.py --config config/local_six_months.json --run-id RUN --input-manifest RUN:ingestion
.\.venv\Scripts\python.exe main_prediction.py --config config/local_six_months.json --run-id RUN --input-manifest RUN:dataset --training-policy auto
.\.venv\Scripts\python.exe main_evaluate.py --config config/local_six_months.json --forecast-run-id RUN

# Kolejny codzienny przebieg po przygotowaniu historii:
.\.venv\Scripts\python.exe main_fetch.py --config config/local_six_months.json --run-id NOWY_RUN
# Następnie transform/prediction/evaluate z NOWY_RUN.
```

Daily nadrabia luki, odczytuje overlap i zmiany oraz uzgadnia starsze dni.
Pierwszy daily bez historii wymaga `--bootstrap-start`. Target to następny dzień
w America/New_York, a nie dzień po ostatniej obserwacji. Przy danych do 20.11
oraz origin 22.11 target wynosi 23.11: faktyczny horyzont od danych to trzy dni.
Po rozpoczęciu target_date publikacja produkcyjna jest blokowana także zegarem Mongo.
Eksperyment historyczny wymaga `--purpose backtest` od początku przebiegu.

Każdy entrypoint ma `--help`, `--dry-run`, `--resume` i manifesty etapów.
Ukończony run z `--resume` nie pobiera nowej wersji danych. `train` wykonuje
nową selekcję; `reuse` wymaga zgodnego artefaktu; `auto` trenuje przy braku modelu
lub po okresie refitu. Konfiguracja, biblioteki i SHA-256 chronią przed przypadkowym
użyciem niezgodnego modelu. Pliki pickle wolno ładować tylko z zaufanego katalogu.

## Dane, zapis i raporty

Żądania API mają jawny limit (20 000 w lokalnym backfillu), keyset po czasie
oraz tekstowym kluczu, pełne półotwarte dni i ograniczone retry dla 429/5xx.
Limit nie oznacza kompletności dnia: strony są pobierane do krótszej odpowiedzi.
Mongo standalone używa trwałego journal i lease, historii zmian A→B→A, checkpointów
oraz sekwencji chroniącej przed opóźnionym zapisem. Paczki do 250 rekordów
zachowują te same reguły odtwarzania po awarii. Wspólna usługa nie jest restartowana.

Kolekcje i zapytania: [mongo_schema.md](docs/mongo_schema.md).
Szczegóły czasu i odzyskiwania: [architecture.md](docs/architecture.md).
Wyniki rzeczywistego przebiegu: [real_run.md](docs/real_run.md).
Trwały katalog runu zawiera manifesty, jakość danych, porównanie modeli,
predykcje walidacyjne/holdout, selekcję i `forecasts.csv`. Model oraz raporty
pozostają poza repozytorium. Nie usuwaj ich podczas czyszczenia workspace.

Podgląd tylko do odczytu:

```powershell
.\.venv\Scripts\python.exe presentation/app.py --config config/local_six_months.json --port 30130
```

[Otwórz lokalne wyniki](http://127.0.0.1:30130). Pokazuje wyłącznie ukończone
prognozy. Ocena przyszłej prognozy czeka na dojrzałe etykiety; wcześniej
`no_mature_labels` nie oznacza zerowego błędu.

## Testy i automatyzacja

```powershell
$env:MONGO_TEST_URI='mongodb://127.0.0.1:27017'
$env:MONGO_TEST_DB_NAME='nyc311_test_local_' + [guid]::NewGuid().ToString('N')
$env:REQUIRE_MONGO_TESTS='1'
$env:MONGOD_TEST_BIN='C:\Program Files\MongoDB\Server\8.2\bin\mongod.exe'
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest --junitxml=artifacts/full-junit.xml
```

Testy tworzą i usuwają wyłącznie własne losowe bazy `nyc311_test_*`.
Test restartu uruchamia osobny mongod z własnym portem i dbPath. Nie zatrzymuje
aplikacyjnego MongoDB. Wyniki: [verification.md](docs/verification.md).

Automatyzacja i wdrożenie znajdują się wyłącznie w osobnym repozytorium
[nyc311-forecasting-ops](https://github.com/PeterPorzuczek/nyc311-forecasting-ops).
Aplikacja udostępnia polecenia niezależne od schedulera:

```powershell
.\.venv\Scripts\python.exe main_refresh.py fetch --config config/production.json
.\.venv\Scripts\python.exe main_refresh.py model --config config/production.json
```

Fetch pomija API, gdy snapshot z dzisiejszego dnia NYC obejmuje kompletne,
dojrzałe dane do dzisiaj minus 2 dni i wersje pokrycia nie zmieniły się.
Następnego dnia wykonuje zwykły import przyrostowy i uzgadnianie korekt.
Model wymaga aktualnego snapshotu, zachowuje jego pochodzenie, publikuje całkowite
liczby zgłoszeń i diagnostykę 36 grup. Ponowienie ukończonego runu jest idempotentne.
Domyślny profil produkcyjny: `config/production.json`.

Walidacja jest rekonstrukcją retrospektywną z danych pobranych obecnie.
Sześć miesięcy nie pokrywa pełnego cyklu rocznego. Nie ma skalibrowanych przedziałów
ani danych pogodowych. Źródła i wyjaśnienia API: [sources.md](docs/sources.md).

## Strojenie z oddzielnym holdoutem

[Raport 20 prób CatBoost](docs/catboost_tuning.md) opisuje przyczyny błędu, nowe cechy,
parametry i porównanie z baseline. Produkcyjny selektor zachowuje średnią czterotygodniową;
profil `production.json` zawiera najlepszą zamrożoną konfigurację kandydata CatBoost
do przyszłych porównań. MAE walidacji: baseline 38,7169, CatBoost 38,8909.
Holdout: baseline 41,7004, CatBoost 41,3780; nie zmieniano progu selekcji po obejrzeniu holdoutu.
