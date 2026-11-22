# Kolekcje MongoDB

Wszystkie `_id` mają wbudowany indeks unique. Pełne definicje dodatkowych
indeksów znajdują się w `MongoDBHandler.ensure_indexes()`.

| Kolekcja | Tożsamość / rola |
|---|---|
| raw_current | `_id=unique_key`, dodatkowy unique(unique_key); pełny payload i hash, revision, first/last seen/changed, dzień i grupy |
| raw_history | `_id=operation_id`, unique(unique_key,revision); tylko obserwowane zmiany biznesowe |
| quarantine | odrzucenia z reason, observed_at, ingestion_run_id |
| pipeline_runs | `_id=run_id`; niezmienny kontekst czasu, konfiguracja, zamrożony plan ingestion i snapshot pointer |
| manifests | `_id=run_id:stage`; mały kontrakt etapu, lineage, status, liczniki, jakość i artefakty |
| checkpoints | `_id=run:stream:range`; osobny kursor czasu i klucza, strony, liczniki, state |
| ingestion_state | osobne dokumenty created i updated; zatwierdzony zakres/okno i jawna zaległość |
| dataset_coverage | `_id=local_date`; complete, observed_at, maturity, qualified_reads, version |
| pipeline_locks | `_id=lock_name`; owner, expires_at, fence, sequence, pending |
| journal | `_id=operation_id`; niezmienny docelowy zapis, opcjonalna historia, status |
| snapshots | `_id=snapshot_id`; completed, as_of_at, zakres, liczba rekordów, wersja słownika |
| snapshot_rows | unique(snapshot_id,unique_key); kopia pochodnych i referencja do history revision |
| snapshot_coverage | unique(snapshot_id,date); zamrożone pokrycie |
| dataset_manifests | `_id=dataset_id`; ukończony panel i feature schema/lineage |
| daily_counts | unique(dataset_id,date,borough,complaint_type_group); request_count lub null, observed_count i coverage |
| features | ten sam unique panelu; wersjonowane cechy przyczynowe |
| model_runs | `_id=hash(selection_run,candidate)`; metryki, błędy, rozbicia, odnośnik do szczegółów |
| models | `_id=model_id`; model współdzielony, znaczenie cech, polityka walidacji/refitu, selection, artifact/hash/wersje |
| diagnostics | `_id=hash(run,group)`; ADF/KPSS i opisowa stabilność, bez nieograniczonych logów |
| prediction_results | `_id=forecast_run_id`; metadane publikacji i selection, completed dopiero po wszystkich wierszach |
| forecasts | unique(forecast_run_id,target_date,borough,complaint_type_group); całkowite y_pred, techniczne expected_count, rounding_policy, model/snapshot, horyzonty, issued/as_of |
| forecast_evaluations | unique(forecast_id,label_version); y_true, y_pred, wersja datasetu, evaluated_at i metryki |
| healthchecks | krótkotrwały sprawdzian praw zapisu/indeksowania w wybranej bazie; własny TTL |

Przykłady w `mongosh`, uruchomionym z URI z env/bez ujawniania hasła w repo:

```javascript
use nyc311_forecasting
const latest = db.prediction_results.find({status: 'completed', purpose: 'production'})
  .sort({issued_at: -1}).limit(1).toArray()[0];
latest && ({run_id: latest.run_id, model: latest.selected_model,
  reason: latest.selection_reason, selection: latest.selection});
latest && db.forecasts.find({forecast_run_id: latest.run_id},
  {_id: 0, target_date: 1, borough: 1, complaint_type_group: 1, y_pred: 1}).toArray();
db.model_runs.find({run_id: latest.selection_run_id},
  {candidate: 1, status: 1, metrics: 1, error: 1});
db.checkpoints.find({run_id: 'daily-example', state: {$ne: 'completed'}});
db.ingestion_state.findOne({_id: 'updated'});
db.dataset_coverage.find({data_maturity_status: {$ne: 'mature'}}).limit(20);
```

Jedna baza obsługuje jeden namespace źródła. Inny dataset źródłowy powinien mieć
osobną bazę, chyba że zostanie zaimplementowana migracja tożsamości.
Baza jest przeznaczona wyłącznie dla tego projektu NYC311.
