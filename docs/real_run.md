# Rzeczywisty przebieg NYC311 — 22.11.2026

Ukończono cały pipeline: wyczyszczenie `nyc311_forecasting`, pełny backfill,
snapshot, panel i cechy, selekcja modelu, trening, zapis prognozy do MongoDB
oraz uruchomienie oceny. Źródłem są rzeczywiste dane NYC Open Data; fixture
HTTP występuje wyłącznie w izolowanych testach.

## Dane i kompletność

- Zakres: **2026-05-21–2026-11-20**, 184 kompletne dni.
- **2 021 898 różnych zgłoszeń**; identyfikator sprawy to `unique_key`.
- **6624 wiersze** dzień × borough × grupa kategorii: 184 × 36.
- Pięć dzielnic + UNKNOWN, pięć kategorii + OTHER; żadnego odrzucania pozostałych kategorii z sumy miasta.
- Kategorie: Noise - Residential, Noise - Street/Sidewalk, Noise - Commercial, Illegal Parking, Blocked Driveway; reszta w OTHER.
- Liczba spraw raw = liczba spraw snapshotu = suma etykiet panelu. Wszystkie 184 dni przeszły kontrolę pobrania i dopuszczenia danych.
- Baza lokalna: `mongodb://127.0.0.1:27017/nyc311_forecasting`, MongoDB standalone 8.2.6.
- Run: `nyc311-catboost-6m-20261122`; konfiguracja: `config/local_six_months.json`.
- Hash konfiguracji: `40f657b02d3a1720c87d903f4c481151d73c2cfd5c8a3ccf2e126970d1735a5d`.
- Commit kodu modelu: `39c1ffd25f95c692b68b105d22ff902b8d31b74c`.
- Początek importu: 2026-11-22 19:17:07.346000+00:00; koniec importu: 2026-11-22 20:20:04.596000+00:00.
- Ukończenie prognozy: 2026-11-22 20:24:50.173000+00:00; modelowanie i publikacja: 245.0 s.

| Kolekcja | Dokumenty |
|---|---:|
| `raw_current` | 2 021 898 |
| `raw_history` | 2 021 898 |
| `snapshot_rows` | 2 021 898 |
| `daily_counts` | 6 624 |
| `features` | 6 624 |
| `models` | 1 |
| `model_runs` | 3 |
| `forecasts` | 36 |
| `diagnostics` | 36 |
| `quarantine` | 0 |
| `forecast_evaluations` | 0 |

Trzy dodatkowe zapytania `count(*)` do źródła porównano z Mongo:

| Dzień | API | MongoDB | Wynik |
|---|---:|---:|---|
| 2026-05-21 | 12 107 | 12 107 | zgodne |
| 2026-07-04 | 13 149 | 13 149 | zgodne |
| 2026-11-20 | 11 173 | 11 173 | zgodne |

Zbiorcze zapytanie `count(*)` dla całych sześciu miesięcy przekroczyło timeout
API. Nie jest przedstawiane jako wykonana kontrola. Kompletność całego importu
opiera się na pełnym odczycie każdego dnia do końca paginacji oraz bilansie
raw/snapshot/panel. Źródło może wprowadzać późniejsze korekty.

## Prostszy model i wybór

Jeden wspólny CatBoostRegressor Poisson wykorzystuje nazwy dzielnic i kategorii,
kalendarz, święta, zliczenia tygodniowe i okna kończące się na rzeczywistym
cutoff. Ma 400 drzew, głębokość 6, learning_rate 0.05, l2_leaf_reg 10,
CPU_THREADS=2, seed=42. Usunięto wcześniejsze modele per seria i korektor reszt
oraz ich zależności. Dwa proste baseline'y stanowią rzeczywisty punkt odniesienia.

Walidacja wyboru: **2026-09-12–2026-10-23**, 3 × 14 dni.
W każdym dniu dostępne są etykiety do target−3; refit co siedem dni.
Wybór na MAE publikowanych liczb całkowitych; CatBoost wymaga co najmniej 2%
przewagi nad najlepszym baseline'em. Parametry nie były dobierane na holdoucie.

| Kandydat | MAE na grupę/dzień | WAPE | RMSE |
|---|---:|---:|---:|
| Średnia z 4 tygodni | 38.717 | 12.65% | 88.134 |
| CatBoost Poisson | 44.673 | 14.59% | 97.637 |
| Ostatni taki dzień tygodnia | 48.104 | 15.71% | 111.786 |

Wybrano **Średnia z 4 tygodni**. Powód: `lowest_selection_MAE`.
Najlepszy baseline wygrał również całe porównanie. CatBoost został poprawnie
wytrenowany i oceniony, ale miał wyższy błąd. Aktywna prognoza wykorzystuje więc
jeszcze prostszą średnią z czterech ostatnich dostępnych takich samych dni tygodnia
dla każdej grupy. Dla poniedziałku 23.11 są to 26.10, 02.11, 09.11 i 16.11.

## Osobny późniejszy test

Holdout: **2026-10-24–2026-11-20**, 28 dni i 1008 obserwacji.
Wybór kandydata został zamrożony przed tym testem. Zwycięzca jest jednocześnie
najlepszym baseline'em, dlatego poniżej jest jeden wynik, bez podwójnego
liczenia tego samego modelu. CatBoost nie służył do wyboru na holdoucie.

| Model | MAE na grupę/dzień | WAPE | RMSE |
|---|---:|---:|---:|
| Średnia z 4 tygodni | 41.700 | 13.23% | 99.193 |

MAE jest średnim bezwzględnym błędem dla jednej kombinacji dzień × obszar ×
kategoria. WAPE to suma błędów bezwzględnych podzielona przez sumę rzeczywistych
zgłoszeń. To błędy prognoz 36 grup, a nie błędy dziennych sum miasta.

## Prognoza przyszłości

Target: **2026-11-23** (następny dzień w America/New_York).
Dane do **2026-11-20**, czyli rzeczywisty horyzont od danych wynosi
trzy dni. Prognoza została opublikowana przed rozpoczęciem target_date.

**Łącznie: 12 654 zgłoszeń.**

| Obszar | Prognoza |
|---|---:|
| BROOKLYN | 4 250 |
| QUEENS | 2 700 |
| BRONX | 2 646 |
| MANHATTAN | 2 633 |
| STATEN ISLAND | 411 |
| UNKNOWN | 14 |
| **RAZEM** | **12 654** |

Wszystkie 36 pól `forecasts.y_pred` to nieujemne liczby całkowite. Stosujemy
`floor(expected_count + 0.5)` na poziomie grup; sumy są sumami tych samych
wierszy. `expected_count` pozostaje wyłącznie techniczną średnią modelu w Mongo;
publiczne API, CSV i interfejs pokazują całkowite prognozy. Błędy średnie mogą
mieć część ułamkową, bo są metrykami, nie liczbą prognozowanych spraw.

W dniu uruchomienia nie ma jeszcze dojrzałych etykiet dla 2026-11-23.
Etap oceny poprawnie pozostawił przyszłą prognozę bez błędu rzeczywistego;
`no_mature_labels` nie oznacza zerowego błędu.

## Naprawy i weryfikacja

- Przerwane pobieranie odpowiedzi Socrata po 113 dniach: dodano retry dla
  `ChunkedEncodingError`, wznowiono od checkpointu bez ponownego czyszczenia bazy.
- Usunięto krótkie lagi względem target, które znikały przy dodatkowym opóźnieniu
  danych; niedawne zliczenia są teraz mierzone względem faktycznego cutoff.
- Sprawdzono skalę Poissona: jedno przejście z log-średniej do średniej,
  bez podwójnej eksponenty i bez mylenia średniej z surowym wynikiem modelu.
- Paczki zapisu raw, historii i danych pochodnych zachowują journal,
  kontrolę sekwencji, checkpointy oraz odtwarzanie po częściowym zapisie.
- **60 testów przeszło**, 0 failed/errors/skipped, 108.35 s; także native Mongo,
  restart osobnego mongod, cały CLI i nowe testy uciętej odpowiedzi.
- Weryfikacja na rzeczywistym wyniku: SHA-256 artefaktu, ponowne wczytanie modelu,
  identyczne średnie i całkowite prognozy, pełne 36 grup oraz zgodność sum.
- Ponowiono cały ukończony pipeline z `-Resume`: kod zakończenia 0, brak
  przyrostu zapisanych danych, modeli i prognoz; szczegóły w `idempotence.json`.

## Artefakty i ograniczenia

Trwały katalog: `C:/Users/pporzuczek/AppData/Local/nyc311/runs/nyc311-catboost-6m-20261122`.
Zawiera `results.json`, `idempotence.json`, `model_comparison.csv`,
`selection_report.json`, predykcje walidacji i holdoutu, `forecasts.csv`,
manifesty, diagnostykę i `results.png`. Kopie kontroli są w
`artifacts/six_months/` w workspace. Podgląd: http://127.0.0.1:30130.

Walidacja jest retrospektywną rekonstrukcją dostępności z danych pobranych
obecnie, a nie odtworzeniem dawnych snapshotów źródła. Profil lokalny dopuszcza
jeden pełny odczyt dni mających co najmniej dwa dni; profil domyślny wymaga dwóch
odczytów oddzielonych 12 godzinami. Sześć miesięcy nie pokrywa pełnego cyklu
rocznego. Brak skalibrowanych przedziałów predykcji i dodatkowych danych pogody.
Nie uruchamiano rzeczywistego kontrolera Jenkins ani agenta Linux.
