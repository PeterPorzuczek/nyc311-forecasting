# Rzeczywisty przebieg NYC311 — 22 listopada 2026

**Cały lokalny pipeline zakończył się poprawnie:** backfill → snapshot → dataset
→ porównanie sześciu modeli → holdout → trening → przyszła prognoza → MongoDB → evaluate.

- Run: `nyc311-real-20261122`; baza **nyc311_forecasting**, MongoDB `localhost:27017`.
- Źródło: publiczny [NYC311 Socrata](https://data.cityofnewyork.us/resource/erm2-nwe9.json).
- Zakres: **26.09–20.11.2026**, 56 dni, **627 734 różnych zgłoszeń**.
- Początek: 2026-11-22 18:25:33.134000+00:00; ingestion ukończony: 2026-11-22 18:58:46.790000+00:00.
- Prognoza opublikowana: 2026-11-22 19:02:30.257000+00:00; czas treningu/selekcji/publikacji 113.625 s.
- Kod obliczeń: `420dea9510113df17e413f63a4a60d88e518e5bf`; konfiguracja: `config/local_bootstrap.json`.
- Origin: 22.11.2026; **target: 23.11.2026, America/New_York**.
- Dane do 20.11; horyzont biznesowy 1 dzień, od ostatnich danych 3 dni.

## Prognoza

Suma oczekiwana: **11,905.39 zgłoszeń** (około 11 905).
Wartości są średnimi prognozowanymi, dlatego mogą być ułamkowe. To sumy sześciu
kategorii dla każdej dzielnicy; w bazie zapisano wszystkie 36 wierszy.

| Dzielnica | Oczekiwana liczba zgłoszeń |
|---|---:|
| BRONX | 2,444.11 |
| BROOKLYN | 3,914.37 |
| MANHATTAN | 2,516.22 |
| QUEENS | 2,630.38 |
| STATEN ISLAND | 384.99 |
| UNKNOWN | 15.32 |

## Porównanie modeli

Selekcja: 31.10–13.11.2026, dwie części po siedem dni, 504 obserwacje grupa-dzień.
MAE jest średnim bezwzględnym błędem liczby zgłoszeń na grupę i dzień;
WAPE to suma błędów bezwzględnych podzielona przez sumę rzeczywistych zgłoszeń.

| Kandydat | MAE | WAPE | Status |
|---|---:|---:|---|
| arimax | 46.76 | 15.26% | ok |
| sarimax | 47.66 | 15.55% | ok |
| weekday_mean4 | 48.45 | 15.81% | ok |
| seasonal_naive | 54.52 | 17.79% | ok |
| hybrid | 56.26 | 18.36% | ok |
| xgboost_poisson | 56.98 | 18.59% | ok |

Wybrano **ARIMAX**, który poprawił MAE najlepszego baseline'u o **3,49%**,
przekraczając wymagany próg 2%. Hybryda i XGBoost zostały faktycznie wytrenowane
oraz ocenione; ich wyniki nie uzasadniały wyboru w tym przebiegu.
Końcowy model ma 34 dopasowania ARIMAX i dwa jawne fallbacki seasonal_naive
na stałych zerowych seriach UNKNOWN: Noise - Residential oraz Blocked Driveway.

Oddzielny holdout **14–20.11.2026**, 252 obserwacje, nie był używany do wyboru:
**MAE 45,4227; RMSE 116,7032; WAPE 13,7910%; bias −2,9425**.
Ocena prognozy na 23.11 zwróciła 0 ocen i 36 brakujących dojrzałych etykiet.
To prawidłowy wynik przed nadejściem dnia prognozy, a nie zerowy błąd prognozy.

## Dane i kontrola zapisów

| Kolekcja | Liczba dokumentów |
|---|---:|
| raw_current | 627,734 |
| raw_history | 627,734 |
| snapshot_rows | 627,734 |
| daily_counts | 2,016 |
| features | 2,016 |
| forecasts | 36 |
| models | 1 |
| model_runs | 6 |
| diagnostics | 36 |
| quarantine | 0 |
| forecast_evaluations | 0 |

- 56/56 dni ukończonych i dopuszczonych według konfiguracji lokalnej.
- Suma dziennych agregatów = liczba rekordów snapshotu = **627 734**.
- UNKNOWN obejmuje 718 rzeczywistych zgłoszeń; niczego nie odrzucono.
- Dla 20.11 niezależne zapytanie count do API i Mongo zwróciły **11 173**.
- Wszystkie 36 prognoz jest skończonych, nieujemnych i ma właściwy target.
- Odtworzenie modelu z pliku oraz kontrola SHA-256 odtworzyły zapisane prognozy
  z tolerancją rtol=1e-9, atol=1e-7.
- Ponowienie całego skryptu z `-Resume` zakończyło się kodem 0 i nie zmieniło
  liczności danych, historii, snapshotu, cech, modeli ani prognoz.
- Lokalny podgląd HTTP zwrócił ukończony run i wszystkie 36 wyników.

## Naprawy i odzyskiwanie

Przed importem usprawniono zapis do Mongo: paczki 250 rekordów, nadal z trwałym
journal, historią, fencing i kontrolą write_sequence. Ograniczono też odpytywanie
lease podczas kopiowania snapshotu do raz na paczkę 1000 rekordów. Testy obejmują
przerwanie i replay częściowych paczek, idempotencję oraz zachowanie A→B→A.

Socrata dwukrotnie wyczerpała budżet ponowień. Diagnostyka potwierdziła HTTP 503
Service unavailable. Po przerwach wznowiono ten sam run od checkpointów;
nie pomijano dni ani nie udawano kompletności. Ostatecznie zatwierdzono 161 stron.
W trzech próbach pipeline odnotowano łącznie 25 wewnętrznych ponowień HTTP.
Logi i manifesty nieudanych prób zachowano w `artifacts/real*`.

## Repozytorium i odtworzenie

Projekt jest samodzielny w `nyc311-forecasting`. Poprzednie materiały i stara
historia Git zostały usunięte z workspace do Kosza. Nowy Git na gałęzi `main`
ma własny root commit; nie skonfigurowano zdalnego repozytorium.

[Komendy lokalne i wznowienie](local_run.md), [README](../README.md),
[schemat Mongo i zapytania](mongo_schema.md), [raport 56 zaliczonych testów](verification.md).
Podgląd: [localhost:30130](http://127.0.0.1:30130).

Trwałe raporty i CSV: `C:/Users/pporzuczek/AppData/Local/nyc311/runs/nyc311-real-20261122`.
Plik modelu: `C:\Users\pporzuczek\AppData\Local\nyc311\models\18ef4593df10f692c4119cf14d04aaf9b347f14ecf69f9c182a9c75448d25863.pickle`.
Podsumowanie maszynowe: `artifacts/real/results.json`; pełne prognozy:
`artifacts/real/forecasts.csv`; porównanie: `artifacts/real/model_comparison.csv`.

## Ograniczenia

To pierwszy lokalny przebieg na 56 dniach, z jednym pełnym odczytem dni starszych
o co najmniej dwa dni. Domyślna konfiguracja nadal wymaga dwóch odczytów oddalonych
12 godzinami oraz dłuższej historii. Pierwszy odczyt nie potwierdza stabilności
źródła. Walidacja jest retrospektywną rekonstrukcją z obecnie pobranych danych,
nie odtworzeniem historycznej wiedzy. Nie ma skalibrowanych przedziałów predykcji.
Nie wykonano wdrożenia na rzeczywistym Jenkinsie ani na Linux.
