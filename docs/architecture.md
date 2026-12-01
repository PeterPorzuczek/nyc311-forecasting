# NYC311 architecture

## Data, time and completeness

The source is NYC311 from 2020 onward. Request identity is the text `unique_key`.
Distinct requests at the same address remain distinct. Inflow is counted using local
`created_date` in America/New_York. Changes to status or closed_date do not alter
inflow counts. Date, borough or category corrections affect the next snapshot/aggregate.

A logical run freezes its origin and target=origin+1. A snapshot freezes the actual
as_of time after all input reads. Historical data fetched now is not assigned a
fictional historical observation timestamp. `retrospective_reconstructed` validation
assumes an explicit publication lag; it does not exactly recreate the provider's
historical knowledge.

The API is read in complete half-open local days. Keyset pagination uses
(created_date, unique_key), or (:updated_at, unique_key) for updates. End-of-day records
are not skipped, and a full page is not treated as a complete day. Repeated cursors,
filter violations, error objects and incorrect key types fail the stage.
429/5xx/transport failures receive bounded retries with backoff and Retry-After support.

A complete read certifies local ingestion completeness. Default maturity requires an
age of at least two days and two full reads separated by 12 hours. NYC citywide
profiles must cover at least 22 local hours, including hour 22 or 23, even when
few or no records were returned. This does not guarantee source finality. Zero
group counts are allowed only within an admitted source day. An incomplete or
unfetched day remains missing. An internal gap blocks transformation.
The maximum admitted data staleness is seven days.

Daily ingestion covers new days, overlap, the change stream, older days least recently
reconciled, and a bounded batch of open requests. Absence from a response does not
mean deletion. Exhausting the page budget produces a partial result that requires
resuming the same run.

## Standalone MongoDB: journal and locking

A shared ingestion lease covers backfill, daily ingestion and snapshots. It has an
owner, expiry, heartbeat and fence. Writes use W=1,j=true; multidocument transactions
are not required.

1. An immutable operation payload enters the journal as prepared.
2. Owner/fence compare-and-set attaches one pending operation and advances the sequence.
3. Changed versions enter raw_history before raw_current.
4. Full raw_current replacement filters for an older write_sequence.
5. The journal becomes applied; the owner clears pending through compare-and-set.
6. A page checkpoint advances only after the entire page is written. Day coverage
   becomes complete only after every page has finished.

A new owner completes its predecessor's pending operation before starting another.
Replay neither overwrites a newer sequence nor invents a new observed_at timestamp.
A fresh HTTP response is a new observation. Batches of up to 250 records and 12 MB BSON
share a journal operation with individual operation_id values of batch_id:index.
Repeated keys within a batch are processed sequentially, preserving A→B→A.
Replay upsert collisions are considered safe only after sequence verification;
other errors and writeConcernErrors propagate. Full replacement removes missing
fields; technical :* fields do not affect the business-content hash.

Snapshots copy a bounded window of unique_key+revision references and derived fields;
they do not load the entire raw database into a DataFrame. Unfinished copies have a
separate generation and are not published. MongoDB aggregation checks count preservation.
Derived data has its own dataset_id and does not overwrite previous snapshots.
Aggregates and features are written in bounded batches through the same journal.

## One shared model

Candidates include seasonal_naive, weekday_mean4 and a global CatBoost model. The first
two are weekly rules. The original CatBoost profile uses Poisson loss; the tuned
production candidate uses MAE with an offset. Both use CPU, a fixed seed and native
borough/complaint_type_group categories. There are no separate fits per series.
See [the frozen tuning report](catboost_tuning.md) for the later configuration.

Numeric features use data only through the cutoff. The 7/28-day windows end at that
cutoff; 7/14/21/28-day lags are relative to the target. Window availability is explicit.
Target-calendar values and known holidays require no future measurements. Missing
features remain NaN; labels are not imputed. Production training rows require at least
28 days of earlier counts. Categories are not manually one-hot encoded.
`has_time=True` preserves chronological training order.

Training, validation and prediction use the same FeatureEngineer. Validation partitions
whole dates into three 14-day folds followed by a 28-day holdout. For target T, labels
through T−3 are available when maturity_days=2. Models refit every seven days; features
between refits may use newer observations as they become available. Holdout data is
not used for early stopping or parameter tuning. Regular production selection uses
validation results.

Selection minimizes MAE of published counts, breaks ties deterministically and requires
CatBoost to improve on the best baseline by at least 2%. Candidate failures are reported.
Short history produces an explicit baseline fallback; no valid baseline blocks publication.
The chosen model and baseline are evaluated on the holdout after selection is frozen.
History is not automatically shortened after a trend change; diagnostics describe
levels, zero counts and mean shifts.

## Integer output and publication

Poisson prediction with prediction_type=Exponent returns expected_count on the mean
scale and must not be exponentiated again. The offset implementation combines raw
margin and baseline before applying the link exactly once. `integer_counts` checks
nonnegativity, finiteness and range, then applies floor(mean+0.5). The same contract
applies to baselines, validation, holdout and publication. MongoDB stores y_pred as an
integer; expected_count remains a separate technical field. CSV and the UI expose
integer forecasts. The city total sums those rows. MAE/WAPE may be fractional.

Models record artifact hashes and library, feature, configuration and code versions.
The actual target forecast must survive a model-file serialization roundtrip before
publication. Models, run metadata and one forecast document per configured group are
stored separately (36 in the original mapping, 42 with the production heat/hot-water split).
Completed status appears only after all writes and checks of application/MongoDB clocks
before the target's local midnight. Readers expose only completed runs.

Evaluation appends versioned results once mature labels exist. It does not modify
the original forecast. Repeating a write does not duplicate evaluations.
Dataset manifests and new publications record their category keys. When evaluating an
older OTHER forecast against expanded labels, the evaluator sums OTHER with the newly
separated types, and admits that sum only if every component is mature. A coarser label
dataset cannot score an expanded forecast. Snapshots remap categories from the original
source payload, including unchanged requests already present in `raw_current`.

Presentation accuracy reads only bounded recent publication, forecast and evaluation
collections, not raw source records. It selects one prospective version per target date
and requires complete checked scope coverage. Model metadata can also contain descriptive
holdout-error summaries for every display scope; these are separate from actual future
forecast evaluations and do not claim calibrated prediction coverage.

## Resume and durability

After an HTTP/MongoDB failure, resume uses the same run_id, configuration and parameters.
It recovers the journal before the checkpoint. Completed snapshots are not fetched again.
Partial transformation/prediction resumes with the same input manifest.
Exit codes: 0 success/no-op, 2 configuration, 3 source/MongoDB/lease,
4 quality/partial, 5 modeling/publication. Each stage requires completed input.

MongoDB, models and reports live outside the workspace. Secrets come from environment
variables/credentials, not arguments, config hashes or logs. Tests use isolated
nyc311_test_* databases. The restart test owns a separate native mongod and does not
stop the user's service.
