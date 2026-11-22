# NYC 311 — dzienna prognoza zgłoszeń

Samodzielny projekt NYC311 z warstwami
extract → load → transform → models → analytics → presentation. Aktywna domena
to liczba **różnych unique_key według lokalnego created_date**, na dzień × borough
× grupę complaint_type. Dane: [NYC 311 od 2020](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9/about_data).

Uruchomienie jest natywne: Python w venv, trwała usługa MongoDB standalone,
zwykły agent Jenkins. CPU, bez wymagania GPU, chmury czy kontenerów.

## Lokalny przebieg na rzeczywistych danych

Projekt znajduje się w `nyc311-forecasting`, z nową historią Git.
MongoDB: `localhost:27017`, baza **nyc311_forecasting**.
Wykonany przebieg: **627 734 zgłoszenia, 36 prognoz na 23.11.2026, wybrany ARIMAX**.
[Wyniki i porównanie modeli](docs/real_run.md). Gotowe polecenia i skrypt całego przebiegu: [uruchomienie lokalne](docs/local_run.md).
Konfiguracja `config/local_bootstrap.json` dopuszcza pierwszy pełny odczyt
56 dni danych, z jawną polityką dojrzałości i skróconymi oknami walidacji.
Konfiguracja domyślna jest przeznaczona dla dłuższej, potwierdzonej historii.

## Zweryfikowane środowisko i przygotowanie hosta — jednorazowo

Wykonane testy: **Windows, CPython 3.12.3, MongoDB standalone 8.2.6**.
Biblioteki: NumPy 2.1.3, pandas 2.2.3, SciPy 1.14.1, statsmodels 0.14.4,
XGBoost 2.1.3, scikit-learn 1.5.2, PyMongo 4.10.1. Pełna rozstrzygnięta lista,
łącznie z zależnościami pośrednimi, jest w `requirements.lock`; testy w
`requirements-test.lock`. Bootstrap wymaga Pythona 3.12 i nie instaluje globalnie.

Docelowy host: Ubuntu 24.04 x86_64, Python 3.12, MongoDB 8.0/8.2 jako usługa,
Jenkins LTS z Java 21 lub 25 i zwykłym agentem. Zgodność mechanizmów sprawdzono
w dokumentacji; **nie wykonano wdrożenia na Linux/Jenkins**. Dokumentacja MongoDB
potwierdza wsparcie Ubuntu 24.04 dla 8.0. Administrator wybiera zatwierdzony patch
Mongo/Jenkinsa i utrzymuje aktualizacje systemowe.

Administrator hosta przygotowuje narzędzia:

```bash
sudo apt-get update
sudo apt-get install -y python3.12 python3.12-venv git curl ca-certificates gnupg libgomp1
```

Zainstaluj MongoDB z oficjalnego repo zgodnie z
[instrukcją Ubuntu 8.0](https://www.mongodb.com/docs/v8.0/tutorial/install-mongodb-on-ubuntu/)
lub odpowiednią instrukcją wybranego 8.2. Zachowaj istniejącą konfigurację,
dbPath poza workspace i bindIp=127.0.0.1. Nie zmieniaj istniejącej instancji
aplikacji tylko po to, aby uruchomić testy.

```bash
# Sprawdzenie i start zainstalowanej usługi; wyłącznie przygotowanie hosta.
sudo systemctl status mongod --no-pager
sudo systemctl start mongod
sudo systemctl enable mongod
```

Zainstaluj natywny Jenkins/agent według [instrukcji Linux](https://www.jenkins.io/doc/book/installing/linux/)
i [polityki Java](https://www.jenkins.io/doc/administration/requirements/java/).
Wymagane pluginy: Pipeline/Declarative Pipeline, Git, Credentials Binding,
Timestamper, JUnit. Etykietę **python-mongo** przypisz do rzeczywistego agenta,
np. użytkownika `jenkins-agent`. Przykład katalogów (administrator, jednorazowo):

```bash
sudo install -d -o jenkins-agent -g jenkins-agent -m 0750 /srv/nyc311/models /srv/nyc311/runs
```

Mongo i agent domyślnie są na tym samym hoście. `127.0.0.1` oznacza host procesu
agenta, nie automatycznie kontroler Jenkins. Agent na innej maszynie potrzebuje
osiągalnego URI z credentials. Aplikacja wymaga praw readWrite do swojej bazy
(w tym tworzenia kolekcji/indeksów); CI osobnych praw do baz `nyc311_test_*`.
Żaden job nie wykonuje sudo, instalacji usług ani restartu wspólnego Mongo.

## Szybki start na Linux — polecenia aplikacji

```bash
cd nyc311-forecasting
bash scripts/bootstrap.sh --test
cp .env.example .env
# Edytuj .env: MONGO_URI, MONGO_DB_NAME i trwałe ścieżki poza workspace.
.venv/bin/python main_healthcheck.py --write --probe-api

# Pierwszy historyczny odczyt. Nie uruchamia treningu po każdym dniu.
.venv/bin/python main_fetch_period.py --start-date 2026-05-01 --end-date 2026-11-20 \
  --run-id backfill-initial --output-manifest artifacts/backfill-initial.json
```

Domyślna dojrzałość wymaga **dwóch pełnych odczytów oddalonych o co najmniej
12 godzin oraz wieku dnia >=2 dni**. Nie jest to gwarancja dostawcy. Po upływie
tego odstępu wykonaj drugi odczyt zakresu jako **nowy run**, aby dopuścić historię:

```bash
.venv/bin/python main_fetch_period.py --start-date 2026-05-01 --end-date 2026-11-20 \
  --run-id backfill-confirmed --output-manifest artifacts/backfill-confirmed.json

# Normalny daily po przygotowaniu historii:
.venv/bin/python main_fetch.py --run-id daily-example --output-manifest artifacts/ingestion.json
.venv/bin/python main_transform.py --input-manifest artifacts/ingestion.json \
  --run-id daily-example --output-manifest artifacts/dataset.json
.venv/bin/python main_prediction.py --input-manifest artifacts/dataset.json \
  --run-id daily-example --calculation-type future_forecast --training-policy auto \
  --output-manifest artifacts/prediction.json
.venv/bin/python main_evaluate.py --forecast-run-id daily-example
# Wszystkie ostatnie ukończone prognozy, po uzyskaniu kolejnych dojrzałych etykiet:
.venv/bin/python main_evaluate.py --max-runs 100
```

Daty powyżej są przykładem z dnia implementacji; wybierz zakres i nowe ID właściwe
dla swojej daty. Jutro jest ustalane z daty inicjalizacji w Nowym Jorku, nigdy z
ostatniej obserwacji. `--forecast-origin-date` pozwala podać dzień jawnie.
Po rozpoczęciu target_date produkcyjna publikacja jest blokowana. Historyczny
eksperyment wymaga `--purpose backtest` już przy fetch; zachowuje rzeczywisty
as_of dzisiejszego pobrania, a nie wymyśloną dawną wiedzę.

Pierwszy daily bez stanu wymaga `--bootstrap-start YYYY-MM-DD` albo backfillu.
Daty backfillu są włączne; `START_DATE`/`END_DATE` mogą zastąpić argumenty.
Brak end oznacza raz ustalony ostatni zakończony dzień według polityki źródła.
Zakres przed 2020 jest odrzucany. Wszystkie entrypointy mają `--help`.

## Windows — środowisko użyte do testów

```powershell
Get-Service MongoDB
# Tylko gdy usługa jest zatrzymana; polecenie administracyjne:
Start-Service MongoDB

$env:PYTHON_BIN = 'C:\Users\pporzuczek\AppData\Local\Programs\Python\Python312\python.exe'
.\scripts\bootstrap.ps1 -Test
$env:MONGO_URI = 'mongodb://127.0.0.1:27017'
$env:MONGO_DB_NAME = 'nyc311_forecasting'
$env:MODEL_ARTIFACT_DIR = "$env:LOCALAPPDATA\nyc311\models"
$env:RUN_ARTIFACT_DIR = "$env:LOCALAPPDATA\nyc311\runs"
.\.venv\Scripts\python.exe main_healthcheck.py --write --probe-api
```

Następnie wykonaj te same entrypointy jak na Linux, zastępując interpreter przez
`.\.venv\Scripts\python.exe`. Nie uruchamiaj `Start-Service` z codziennego joba.
Ścieżka Python312 powyżej odpowiada sprawdzonemu komputerowi; na innym hoście
podaj własną ścieżkę. Systemowe polecenie `python` może wskazywać inną wersję.

## Konfiguracja i wznowienie

`config/default.json` zawiera wszystkie ustawienia. `--config` przyjmuje JSON;
pominięte pola dostają jawne wartości domyślne. `.env` z katalogu repo jest
ładowany lokalnie bez nadpisywania istniejących env. Jenkins przekazuje env
przez parametry/credentials. MONGO_URI i token nie występują w argumentach,
manifestach, config_hash ani logach. PAGE_SIZE, LOOKBACK_DAYS, CPU_THREADS mogą
nadpisać JSON; `--page-size` nadpisuje page size. Zmiana konfiguracji wymaga nowego ID.

- Domyślnie 5 boroughs i UNKNOWN; 5 wymienionych kategorii + OTHER.
- PAGE_SIZE=5000, LOOKBACK_DAYS=7, CPU_THREADS=2.
- Daily: maks. 200 stron na próbę, 2 starsze dni reconciliation, 500 starych otwartych kluczy.
- Dojrzałość: 2 dni, 2 odczyty, 12h odstępu. max_staleness_days=7.
- Walidacja: 3×14 dni, późniejszy holdout 28, min trening 90 dni, refit co 7 dni,
  maks. 730 dni historii, limit czasu kandydata 1800 s.
- Brak końcowych etykiet jest raportowany jako brak oceny, nie zerowy błąd.

```bash
# Kontynuacja tej samej logicznej próby, np. po wyczerpaniu budżetu odczytu:
.venv/bin/python main_fetch.py --run-id daily-example --resume --output-manifest artifacts/ingestion.json
.venv/bin/python main_transform.py --run-id daily-example --resume \
  --input-manifest daily-example:ingestion --output-manifest artifacts/dataset.json
.venv/bin/python main_prediction.py --run-id daily-example --resume \
  --input-manifest daily-example:dataset --training-policy auto

# Plan bez zapisów, indeksów i modeli:
.venv/bin/python main_fetch_period.py --start-date 2026-11-01 --end-date 2026-11-02 \
  --run-id preview --dry-run
```

Resume wymaga istniejącego ID i zgodnych parametrów; nie odświeża danych ani dat
ukończonego runu. Nowe dane wymagają nowego ID. `train` wykonuje selekcję/refit;
`reuse --model-id ID` wymaga zgodnego modelu, a bez ID wybiera ostatni zgodny
ukończony; `auto` trenuje przy braku modelu albo po okresie refitu. Historia
porównań przy reuse pozostaje przypisana do `selection_run_id`.

Kody: 0 sukces/no-op, 2 konfiguracja/kontrakt, 3 API/Mongo/lease, 4 jakość/partial,
5 modelowanie/publikacja. Partial blokuje kolejne etapy i w Jenkins daje FAILURE.
Poprawny baseline fallback może dać 0 z zapisanym powodem. Brak prognozy nie jest
udanym forecastem. Diagnostyka błędu nie loguje tekstu wyjątku sterownika Mongo.

## Jenkins

Utwórz Pipeline from SCM, wskazując jeden z plików:

| Plik | Rola |
|---|---|
| jenkins/Jenkinsfile.ci | venv, przypięte zależności, lint, units, obowiązkowe natywne integracyjne/smoke/restart |
| jenkins/Jenkinsfile.backfill | daty → import historyczny → raport; bez automatycznego treningu |
| jenkins/Jenkinsfile.daily | health → import i kompletność → preprocessing → train/reuse/forecast → ocena |

Wszystkie etapy jednego joba pozostają na jednym agencie `python-mongo`.
Każdy checkout ma własny venv. `disableConcurrentBuilds()` dotyczy jednego joba;
lease w Mongo koordynuje także inne joby i lokalne CLI. Nie ma abortPrevious.
Harmonogram przykładowy to `TZ=America/New_York`, `H 10 * * *` — dostosuj go do
faktycznej publikacji, nie traktuj wczoraj jako automatycznie kompletnego.

Parametry: RUN_ID (puste tworzy ID builda), RESUME, START_DATE, END_DATE,
FORECAST_ORIGIN_DATE (daily), CONFIG_PATH, PYTHON_BIN, MONGO_DB_NAME,
MODEL_ARTIFACT_DIR, RUN_ARTIFACT_DIR, TRAINING_POLICY (daily).
Przy retry podaj oryginalny RUN_ID i RESUME=true.

Credentials typu **Secret text**: MONGO_CREDENTIAL_ID zawiera całe URI;
SOCRATA_TOKEN_CREDENTIAL_ID jest opcjonalne. Puste ID pomija binding; lokalne
Mongo bez auth i publiczny odczyt API działają bez sekretów. CI ma odrębny
MONGO_TEST_CREDENTIAL_ID oraz MONGOD_TEST_BIN dla osobnej instancji restart-testu.
CI generuje unikalną nazwę bazy z prefiksem `nyc311_test_`; nie tworzy nowej
bazy aplikacyjnej per build. W `post always` są raporty/manifesty i JUnit.
Niedostępny Mongo testowy jest błędem CI, nie pomyślnym skipem.

`MODEL_ARTIFACT_DIR` i `RUN_ARTIFACT_DIR` muszą być bezwzględne i poza workspace.
Kod sprawdza ten warunek. Czyszczenie workspace/venv nie usuwa Mongo ani modeli.
Małe raporty są kopiowane do `artifacts/reports` dla Jenkins; ta kopia nie jest
jedynym trwałym egzemplarzem. Zawartość `/srv/nyc311` należy objąć backupem.

## Testy bez kontenerów

```bash
bash scripts/bootstrap.sh --test
.venv/bin/python -m ruff check .
.venv/bin/python -m pytest -m 'not integration' --junitxml=artifacts/unit-junit.xml

export MONGO_TEST_URI=mongodb://127.0.0.1:27017
export MONGO_TEST_DB_NAME=nyc311_test_$(date +%Y%m%d)_$(date +%s)
export MONGOD_TEST_BIN=/usr/bin/mongod
export REQUIRE_MONGO_TESTS=1
.venv/bin/python -m pytest --junitxml=artifacts/full-junit.xml
```

Windows:

```powershell
$env:MONGO_TEST_URI='mongodb://127.0.0.1:27017'
$env:MONGO_TEST_DB_NAME='nyc311_test_local_' + [guid]::NewGuid().ToString('N')
$env:MONGOD_TEST_BIN='C:\Program Files\MongoDB\Server\8.2\bin\mongod.exe'
$env:REQUIRE_MONGO_TESTS='1'
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest --junitxml=artifacts/full-junit.xml
```

Fixture dodaje kolejny losowy suffix i usuwa wyłącznie własną bazę. Odrzuca
nazwy aplikacyjne i niewłaściwy prefiks. Unit tests nie potrzebują Mongo; lokalnie
brak jawnego URI/nazwy może dać skip integracji. REQUIRE_MONGO_TESTS=1 zabrania
takiego pominięcia. Restart test uruchamia tylko własny mongod z nowym dbPath
i portem; nie zatrzymuje usługi aplikacji ani Jenkinsa. Smoke używa interpretera
venv, lokalnego deterministycznego serwera HTTP i prawdziwego Mongo.

## Wyniki i ograniczenia

Trwały katalog każdego runu: ingestion_summary.json, dataset_quality.json,
model_comparison.csv/json, selection_report.json, forecasts.csv, manifest.json,
run_report.json, diagnostyka i szczegóły walidacji. Mongo zawiera rozdzielone
modele, prognozy i wersjonowane oceny. Zobacz [schemat i zapytania](docs/mongo_schema.md).

Podgląd opcjonalny, uruchamiany osobno:

```bash
.venv/bin/python presentation/app.py --port 30130
```

Otwórz [lokalny podgląd](http://127.0.0.1:30130). Odczyty są ograniczone i
paginowane, pokazują ukończone runy, target_date, modele/powody z pól strukturalnych
i faktyczne etykiety dopiero po ich dopuszczeniu. Serwer nie jest częścią batcha.

API nie daje transakcyjnego snapshotu; overlap i reconciliation ograniczają
skutki rewizji, nie gwarantują poznania wszystkich pośrednich zmian. Pełny historyczny
import NYC może być kosztowny: journal preferuje prostą odtwarzalność standalone,
a snapshot kopiuje referencje do wersji z ograniczonego okna. Nie przeprowadzono
benchmarku pełnej wieloletniej bazy. Lokalną ocenę na 56 dniach rzeczywistych
danych opisuje [raport przebiegu](docs/real_run.md).
Brak skalibrowanych przedziałów predykcji. Dokładny point-in-time backtest
jest poza tą wersją; raporty uczciwie oznaczają rekonstrukcję retrospektywną.

Szczegóły: [architektura/czas/awarie](docs/architecture.md),
[testy akceptacyjne](docs/acceptance.md),
[raport wykonania](docs/verification.md), [zweryfikowane źródła](docs/sources.md).
