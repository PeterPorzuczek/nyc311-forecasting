# Weryfikacja lokalna — 2026-11-22

Środowisko: Windows, CPython 3.12.3 w venv, MongoDB standalone 8.2.6
na localhost:27017. Baza aplikacji: nyc311_forecasting.

## Testy wykonane po zmianach

- Pełny pytest: **56 passed, 0 failed, 0 errors, 0 skipped**, 145,49 s.
- Ruff: bez błędów. `python -m pip check`: brak konfliktów zależności.
- Testy integracyjne wykonywały rzeczywiste operacje na lokalnym MongoDB.
- Zapis paczkami: idempotencja, A→B→A, usuwanie pól, kwarantanna,
  przerwanie na granicach prepared/authorized/history/current/applied,
  odzyskanie częściowo zapisanej paczki i ochrona nowszej sekwencji.
- Pipeline: fixture HTTP → CLI → snapshot/dataset → sześciu kandydatów
  → przyszła prognoza → zapis i wznowienie bez duplikacji.
- Modele: prognoza poziomu przy d=1, Poisson, temporalne OOF, selekcja,
  fallback, zapis/odczyt modelu, reuse oraz weryfikacja hasha.
- Osobna natywna instancja mongod: dane przetrwały restart; testy nie
  zatrzymywały aplikacyjnej usługi MongoDB.
- Odtworzenie testowego workspace/venv zachowało trwałe modele i manifesty.

Raport: `artifacts/full-junit.xml`; log: `artifacts/full-tests.log`.
Testy korzystały z własnych baz `nyc311_test_*` z losowym sufiksem,
nie z bazy aplikacji. Sprzątanie usuwało wyłącznie bazy danego testu.

## Dane rzeczywiste

Przebieg `nyc311-real-20261122` pobiera publiczne NYC311 przez Socrata.
Liczności, wynik prognozy, porównanie modeli, holdout oraz napotkane błędy
są opisane osobno w [raporcie danych rzeczywistych](real_run.md).
Polecenia odtworzenia i wznowienia: [local_run.md](local_run.md).

## Niewykonane i ograniczenia

Nie uruchamiano pipeline na rzeczywistym Jenkinsie ani Linux. Nie wykonano
wieloletniego importu całego NYC311. Walidacja używa historii pobranej obecnie
(retrospective_reconstructed), nie historycznych snapshotów wiedzy.
Przedziały predykcji nie są skalibrowane. Domyślna konfiguracja wymaga dłuższej
historii i dwóch odczytów; konfiguracja lokalnego pierwszego przebiegu jawnie
przyjmuje jeden pełny odczyt dni starszych o co najmniej dwa dni.
