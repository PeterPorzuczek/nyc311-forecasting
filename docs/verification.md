# Raport weryfikacji NYC311

Projekt samodzielny, lokalne środowisko Windows i MongoDB. Raport przebiegu na danych rzeczywistych: [real_run.md](real_run.md).

## Faktycznie wykonane

| Sprawdzenie | Wynik |
|---|---|
| Interpreter venv | CPython 3.12.3, Windows 11; odróżniony od systemowego 3.11.9 |
| MongoDB | 8.2.6, lokalna natywna usługa standalone |
| Pełny pytest po zmianach aplikacji | **49 passed, 0 failed, 0 errors, 0 skipped**, 120.98 s |
| Dodatkowy test ochrony restartu przed obcą instancją na porcie | 1 passed, 3.89 s |
| Ruff / git diff --check | bez błędów |
| python -m pip check | No broken requirements found |
| scripts/bootstrap.ps1 -Test | wykonany z PYTHON_BIN wskazującym Python312 |
| Lockfile, --ignore-installed --dry-run | wszystkie przypięte pakiety rozwiązane dla Windows CPython 3.12 |
| API Socrata | metadane tekstowego unique_key, :updated_at filter/order; mały odczyt HTTP 200, osobna próba timeout |
| Native E2E | fixture HTTP → CLI → Mongo → snapshot/dataset → sześciu kandydatów → prognozy/diagnostyka |
| Idempotencja E2E | --resume bez nowych spraw, wersji historii ani forecastów |
| Modele | d=1 poziomy, Poisson mean/link, wewnętrzne OOF, deterministyczność, fallback, roundtrip, reuse/hash |
| Restart | osobny natywny mongod z własnym portem/dbPath; dane zachowane po restarcie |
| Trwałość | usunięcie fixture workspace i odtworzenie venv zachowało Mongo/modele/manifesty |

Raport pełnej serii: `artifacts/full-junit.xml`. Dodatkowy test:
`artifacts/restart-guard-junit.xml`. Przebieg CLI i liczności:
`artifacts/smoke-execution.json`. Podsumowanie maszynowe:
`artifacts/verification-summary.json`. Raporty są lokalnymi artefaktami,
ignorowanymi przez Git.

Smoke używał **69 syntetycznych spraw**, 35 dni i 2 skonfigurowanych grup.
Wygenerował **2 wiersze przyszłych prognoz**; sprawdził business_horizon=1,
effective_horizon=3. Wybrana rodzina na tej fixture: **hybrid**. To sprawdzenie
działania, nie dowód przewagi hybrydy ani skuteczności na danych rzeczywistych.
Oddzielny test krótkiej historii sprawdził baseline fallback i reuse w nowym runie.

Naprawy wykryte przez testy/przegląd: jawny base_score Poissona; odzyskiwanie
pomiędzy checkpointem i coverage/watermarkiem; brak fikcyjnego ponownego odczytu
po gotowym snapshocie; brak przeskoku przez rozłączne backfille; monotoniczny
watermark; serwerowy zegar przy atomowej publikacji; diagnostyka awarii nie
zasłania pierwotnego wyjątku. Mapa do 42 scenariuszy: `acceptance.md`.

Użyto odrębnych baz `nyc311_test_*`; fixture usuwała wyłącznie własną losową
bazę. Nie importowano produkcyjnych danych do nyc311_forecasting ani nie
restartowano wspólnej usługi Mongo/Jenkinsa. Usługa Mongo pozostała uruchomiona.

## Niewykonane i ograniczenia

- Brak uruchomienia na prawdziwym Jenkinsie: nie przygotowano kontrolera/agenta
  z pluginami i credentials. Jenkinsfile sprawdzono pod kątem kontraktów,
  nie linterem działającego kontrolera.
- Brak wykonania na Linux. Instrukcja/agent są przygotowane dla Ubuntu 24.04
  i Python 3.12; zgodność usług sprawdzono w dokumentacji.
- Nie pobrano wieloletniego NYC311, nie wykonano benchmarku pełnego wolumenu
  ani oceny skuteczności na prawdziwych danych. Rzeczywisty API sprawdzał kontrakt.
- Journal per operacja i snapshot referencji preferują odtwarzalność standalone
  kosztem liczby zapisów; potrzebny pomiar kosztu na docelowym hoście.
- Walidacja jest retrospective_reconstructed. Pełny historyczny point-in-time
  backtest i skalibrowane przedziały nie są zaimplementowane ani deklarowane.

Dokładne komendy instalacji/usługi, backfill/daily, transform, train/reuse,
evaluate, testów oraz credentials Jenkins: README. Kolekcje i zapytania:
`mongo_schema.md`; kolejność odzyskiwania: `architecture.md`.
