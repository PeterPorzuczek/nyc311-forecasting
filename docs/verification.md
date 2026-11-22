# Weryfikacja CatBoost — 2026-11-22

Windows, CPython 3.12.3, CatBoost 1.2.10, MongoDB standalone 8.2.6.
Pełny pytest po zmianach: **60 passed, 0 failed, 0 errors, 0 skipped**, 108,35 s.
Raport: artifacts/catboost-full-junit.xml; log: artifacts/catboost-full-tests.log.
Ruff i pip check przeszły bez błędów. Mapa scenariuszy: acceptance.md.

Testy obejmują rzeczywisty Mongo, restart osobnego mongod, pełny fixture HTTP
→ CLI → trzy kandydatury → całkowite prognozy i wznowienie bez duplikatów.
Sprawdzają także Poissona, kategorie, serializację, zero/brak danych, przyczynowość
cech oraz metryki publikowanych wartości. Fixture używa tylko własnych losowych
baz nyc311_test_*. Nie zatrzymuje usługi MongoDB użytkownika.

Wyniki danych rzeczywistych są osobno w real_run.md. Nie wykonano wdrożenia
na Jenkinsie ani Linux. Walidacja nie odtwarza historycznych snapshotów wiedzy.

Dodatkowy test stałych poziomów 100 i 3000 sprawdza zgodność skali oraz odporność
cech na dodatkowy dzień opóźnienia danych. Usunięto krótkie opóźnienia względem
target; ostatnie dni są liczone względem rzeczywistego cutoff.

Zapis paczkami danych pochodnych ma osobny test przerwania po częściowej publikacji
cech i ponowienia bez duplikacji. Zbiór nie jest publikowany przed kompletem zapisów.

Podczas rzeczywistego backfillu API przerwało transfer (`ChunkedEncodingError`).
Dodano ograniczone ponawianie identycznego żądania. Dwa nowe testy potwierdzają
odzyskanie pełnej strony oraz błąd po wyczerpaniu prób — nigdy fałszywy pusty dzień.
Przebieg wznowiono z checkpointu po 113 kompletnych dniach, bez czyszczenia danych.

## Aktualizacja 22.11.2026 — tuning i automatyzacja

- `ruff check .`: poprawnie.
- Pełny zestaw na natywnym MongoDB: **72 passed**, 127,73 s, bez pominięć.
- Raport: `artifacts/automation-final-junit.xml`.
- Testy świeżości pokrycia: kompletny snapshot daje zero API, następny dzień, luka,
  częściowe pokrycie lub nowa wersja danych unieważniają skrót.
- Chwilowa blokada pliku Windows wykryta w pierwszym przebiegu została naprawiona
  ograniczonym ponawianiem atomowego rename; trwały błąd dostępu nadal kończy operację błędem.
- [Strojenie CatBoost](catboost_tuning.md): 20 prób bez odczytu holdoutu, zamrożenie
  finalisty, końcowa ocena i zachowanie baseline zgodnie z progiem 2%.
- Bieżące wdrożenie Jenkins jest dokumentowane w osobnym repozytorium
  [nyc311-forecasting-ops](https://github.com/PeterPorzuczek/nyc311-forecasting-ops).
  Wcześniejsze stwierdzenia o braku testów Jenkinsa opisują historyczny pierwszy run.
