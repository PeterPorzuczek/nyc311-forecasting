# Strojenie CatBoost bez używania holdoutu — 22 listopada 2026

## Decyzja

W produkcji pozostaje `weekday_mean4`. Najlepszy CatBoost ma **gorsze MAE walidacji**
(38,8909 vs 38,7169), a na holdoucie **nieznacznie lepsze MAE** (41,3780 vs 41,7004).
Nie należy przedstawiać tego jako zwycięstwa baseline na holdoucie.
CatBoost nie przeszedł warunku poprawy MAE walidacji o co najmniej 2%, ustalonego przed
otwarciem holdoutu. Przewaga 0,77% na holdoucie nie zmienia tej reguły po fakcie.
RMSE holdoutu także przemawia za baseline: 99,1931 vs 101,5571.

`config/production.json` zachowuje najlepsze zamrożone parametry **kandydata** CatBoost.
Zaplanowane porównania obejmują zatem poprawiony wariant, średnią czterotygodniową i
seasonal naive. Samo ustawienie parametrów CatBoost nie wymusza jego wyboru.
Na obecnych danych selektor wybiera średnią czterotygodniową; kolejne refity mogą
zmienić model wyłącznie według tej samej reguły walidacji.

## Dlaczego pierwotny CatBoost przegrał

- Odtworzony wynik oryginału: MAE **44,6726**, wobec **38,7169** średniej 4 tygodni.
  Błąd treningowy był znacznie mniejszy (średnio ok. 20,36), co wskazuje na słabą
  generalizację. Sześć miesięcy danych ogranicza wiarygodność cech rocznych.
- Usunięcie `month`, `year_sin`, `year_cos` i `history_days` obniżyło MAE do **41,9034**.
  To kontrolowana ablacja tych cech, a nie dowód, że każda cecha czasu jest szkodliwa.
- Dodanie cech tygodniowych bez zmiany konstrukcji modelu dało **42,7903**:
  większa liczba cech sama w sobie nie wystarczyła.
- Około **78% nadmiarowego błędu bezwzględnego** oryginalnego CatBoost pochodziło
  z `OTHER` i `Illegal Parking`. Przykład: Brooklyn / Illegal Parking — 117,21 vs 70,83.
- Poisson nie optymalizuje bezpośrednio MAE. Kontrolowana zamiana celu na MAE przy
  starych cechach poprawiła wynik do **41,1634**, ale nadal nie pokonała baseline.

## Co zmieniono

Cechy v3 opisują serię obszar × kategoria, dzień tygodnia × kategorię, medianę 4
oraz średnią i zmienność poprzednich takich samych dni tygodnia, trend tygodniowy,
relacje poziomu ostatnich 7/28 dni oraz odchylenia od typowego dnia tygodnia.
Wszystkie obliczane są wyłącznie z historii dostępnej w momencie prognozy.
Zamiast odtwarzać cały poziom od zera, wariant z offsetem uczy korekty średniej 4 tygodni.
Poisson ma offset w skali logarytmicznej, MAE w skali liczby zgłoszeń.
Testy sprawdzają obie skale, dostępność danych i odtworzenie po serializacji.

Najlepszy wariant: **MAE, offset, cechy seasonal/v3, depth=4, iterations=300,
learning_rate=0.05, l2_leaf_reg=100, seed=42, CPU threads=2**.
Zmniejszył MAE względem starego CatBoost o ok. **12,9%**.

## Protokół

Dane: 184 dni, 21.05–20.11.2026, 36 grup, 2 021 898 unikalnych zgłoszeń.
Walidacja: **12.09–23.10**, trzy bloki po 14 dni, 1512 prognoz.
Holdout: **24.10–20.11**, 1008 prognoz. Refit co 7 dni, cutoff T−3 przy
opóźnieniu dojrzałości 2 dni. Późniejsze daty oceny mogą korzystać z wcześniejszych
etykiet po ich udostępnieniu, identycznie dla obu metod.
Metryka wyboru: MAE policzone po zaokrągleniu nieujemnych prognoz do liczb całkowitych.
Każdy dzień × grupa ma taką samą wagę.

Siatkę 20 prób zapisano przed strojeniem. Zapytanie treningowe do Mongo miało
`date <= 2026-10-23` (5616 wierszy); nie odczytywało wierszy holdoutu.
Po zakończeniu wszystkich prób zapisano `frozen_selection.json`, a dopiero potem
uruchomiono końcową ocenę. Holdout służył wyłącznie wcześniej określonej bramce
wdrożenia, nigdy do cech ani parametrów. Historyczny wynik baseline na tym okresie
był znany z poprzedniego uruchomienia — nie jest to nowo zebrany, niezależny okres.
Po obejrzeniu holdoutu nie wykonywano kolejnych prób strojenia.

| Wariant | MAE walidacji | MAE holdoutu | RMSE holdoutu |
|---|---:|---:|---:|
| Średnia 4 tygodni | 38,7169 | 41,7004 | 99,1931 |
| Oryginalny CatBoost Poisson | 44,6726 | nie oceniano ponownie | — |
| Zamrożony CatBoost MAE z offsetem | 38,8909 | 41,3780 | 101,5571 |

## Pełna siatka — wyłącznie walidacja

| Próba | MAE | RMSE | WAPE |
|---|---:|---:|---:|
| offset_m4_300 | 38.8909 | 91.6841 | 12.703% |
| offset_m4_100 | 38.9874 | 90.8039 | 12.735% |
| mae_small | 39.1733 | 88.1200 | 12.795% |
| offset_m4_600 | 39.1938 | 91.6203 | 12.802% |
| offset_m2_100 | 39.2216 | 90.1528 | 12.811% |
| offset_p2_100 | 39.3492 | 91.8047 | 12.853% |
| offset_m2_300 | 39.4107 | 91.7727 | 12.873% |
| mae_deep | 39.5397 | 88.6765 | 12.915% |
| offset_p3_100 | 39.6217 | 92.1440 | 12.942% |
| offset_p4_300 | 39.7778 | 91.9816 | 12.993% |
| offset_p3_300 | 40.0708 | 92.5839 | 13.089% |
| offset_p4_600 | 40.0714 | 91.7113 | 13.089% |
| offset_p2_300 | 40.1548 | 94.5952 | 13.116% |
| poisson_deep_regularized | 40.7672 | 89.8809 | 13.316% |
| legacy_mae_ablation | 41.1634 | 92.1197 | 13.445% |
| stationary_ablation | 41.9034 | 88.9504 | 13.687% |
| poisson_regularized | 42.0390 | 90.3839 | 13.731% |
| poisson_small | 42.3221 | 90.6795 | 13.824% |
| seasonal_ablation | 42.7903 | 95.4710 | 13.977% |
| legacy_reproduction | 44.6726 | 97.6373 | 14.592% |

## Audyt i ograniczenia

Pełne protokoły, predykcje walidacyjne, raporty foldów, importances, checksumy i decyzja
są w lokalnym `artifacts/tuning_20261122` oraz trwałym katalogu
`%LOCALAPPDATA%/nyc311/runs/nyc311-tuning-20261122`. Decyzję zapisano też w Mongo
w kolekcji `tuning_runs`. Publiczna tabela porównawcza jest w
[wynikach JSON](results/tuning_20261122.json).

W trakcie eksperymentu ograniczono także pomocnicze obliczenia CatBoost do 2 wątków.
Poprzedni protokół i log pozostały w `runtime_v1`, a zmiana ma osobny audyt.
Odtworzenie starego modelu po tej zmianie dało identyczny MAE. Nie wykazano przyspieszenia.
Po zamknięciu eksperymentu dodano ponawianie atomowego zapisu JSON przy chwilowych
blokadach pliku Windows; ta późniejsza zmiana nie zmieniła wyników modeli.

Walidacja jest retrospektywną rekonstrukcją dostępności z jednego obecnego snapshotu.
Nie odtwarza wszystkich historycznych rewizji źródła. 184 dni nie obejmuje pełnego
roku, 20 prób daje ryzyko dopasowania do walidacji, a mała przewaga holdoutu nie jest
dowodem stabilnej przewagi. Kolejne niezależne prognozy są oceniane po dojrzeniu danych.

Dokumentacja: [CatBoost Pool baseline](https://catboost.ai/docs/en/concepts/python-reference_pool),
[Poisson i MAE](https://catboost.ai/docs/en/concepts/loss-functions-regression).
