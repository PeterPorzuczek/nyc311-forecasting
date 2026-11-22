# Lokalny przebieg sześciu miesięcy

Konfiguracja: `config/local_six_months.json`. Zakres 21.05–20.11.2026
obejmuje sześć miesięcy kalendarzowych (184 dni), kończąc się dwa dni przed origin.
Mongo: `localhost:27017/nyc311_forecasting`. Baza została wyczyszczona na jawne
żądanie użytkownika przed tym importem; zwykłe uruchomienie skryptu jej nie usuwa.

```sh
python scripts/run_local.py --run-id nyc311-catboost-6m-20261122 --start-date 2026-05-21 --end-date 2026-11-20
python scripts/run_local.py --run-id nyc311-catboost-6m-20261122 --start-date 2026-05-21 --end-date 2026-11-20 --resume
```

Skrypt przerywa po błędzie etapu. Wznowienie zachowuje checkpoint, kontekst czasu
oraz snapshot. Nowe obserwacje wymagają nowego ID. Szczegółowe komendy przygotowania
hosta, poszczególnych etapów oraz testów są w [README](../README.md).

Pierwsze pobranie używa jednego kompletnego odczytu dnia starszego o co najmniej
dwa dni. Domyślny profil wymaga dodatkowego odczytu po 12 godzinach. Nie oznacza
to gwarancji, że dostawca nie wprowadzi późniejszej korekty.

Trwałe modele: `C:/Users/pporzuczek/AppData/Local/nyc311/models`.
Trwałe raporty: `C:/Users/pporzuczek/AppData/Local/nyc311/runs/nyc311-catboost-6m-20261122`.
Wyniki i ich ograniczenia: [real_run.md](real_run.md).
