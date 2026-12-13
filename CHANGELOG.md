# Changes

## 1.2.0

This release records the production improvements deployed during December 2026.
It preserves previous releases and the archived experiments. The full narrative,
operating boundaries and library decision are in `docs/RELEASE_1_2.md`.

* Add the supplied NYC Tomorrow SVG identity, an author link and a compact responsive header with keyboard focus and light and dark themes. Keep the location filter beside the map and combine the history controls without changing stored forecasts.

* Report exhausted temporary Socrata transport and server failures with exit status 75 and a structured failure record. Operations can resume the same ingestion run after a bounded pause without discarding page checkpoints.
* Keep permanent HTTP errors, rate limits exceeding the configured wait budget and invalid responses nonrestartable. Data admission, model selection and previously published forecasts remain unchanged.
* Enable the tested relative-residual CatBoost MAE candidate in NYC production. Normalize count features and residual targets by the available four-week weekday level with a floor of 20; retain absolute-count MAE through scale weights and restore count units at prediction time.
* Preserve the 2% baseline improvement gate, temporal validation and disabled-mode configuration hashes. New configuration identity forces a compatible training run while old serialized models and publications retain their behavior.
* Record and display the candidate's target transformation in Model & publication details, including runs where the statistical baseline wins. See `docs/catboost_relative_residual.md` for retrospective results and limitations.
* Recognize NYC's `Heat/Hot Water` source label alongside `HEAT/HOT WATER`, using the versioned `nyc311-groups-v3-heat-aliases` mapping in ingestion and newly built snapshots. Previously these requests were assigned to Other.
* Invalidate model reuse through the new production configuration hash. Preserve original source payloads, old snapshots and published predictions; corrected observations require a new dataset and evaluation version.
* Explain provisional observations using saved admission reasons, citywide count revisions and hourly coverage, including multiple pending checks.
* Show the saved source check time and the next planned 10:00 New York recheck cycle. Distinguish pending results from confirmed job activity or acceptance.
* Keep missing diagnostic evidence explicit and retain admission rules and scoring unchanged.

## 1.1.2

* Use Python integer arithmetic for paired bootstrap errors before floating aggregation, avoiding unsigned wrap and loss of unit differences above 2^53.
* Cover underprediction, negative paired differences and input preservation for NumPy unsigned, pandas nullable unsigned, signed and floating counts.
* Preserve the v1.1.1 release tag and its Zenodo archive. The fix does not change model fitting, selection or the archived signed/floating forecast comparisons.

* Apply citywide hourly coverage checks to low count and empty NYC source days.
* Prevent stalled partial publication from becoming a training label or a scored actual.
* Replay the 679 observed versus 10577 forecast incident in a MongoDB regression test.

## 1.1.1

* Report the number of temporal blocks and distinct bootstrap differences.
* Document the exploratory level versus weekday comparison and its two block limit.
* Clarify that GitHub label categories describe extraction time, without maturity guarantees.
* Prepare citation metadata for the Zenodo archive of the numbered release.

## 1.1.0

* Add an explicitly enabled rolling 28 day level baseline without changing NYC production defaults.
* Compare paired errors using circular date blocks and retain the interval assumptions.
* Use neutral feature schema names for event experiments while preserving legacy artifacts.
* Add auditable label categories and an archived ten repository GitHub example.
* Record that the extended model comparison followed inspection of the original holdout.
* Supply LICENSE.txt alongside the existing MIT LICENSE file.

## 1.0.0

The first numbered research release preserves the existing NYC task interface.

* Extract neutral event preparation into event_forecast with a compatible NYC adapter.
* Add an explicit holiday policy and groups for experiments outside NYC.
* Export public GitHub issue creation events with checked pagination and coverage.
* Freeze model selection before reporting all candidate holdouts.
* Add native MongoDB application CI and retain exact revision evidence.
* Document source limitations, comparison tools and reproducible experiments.
* Remove internal agent planning documents from the maintained documentation.

The live NYC source and geographic viewer remain domain specific. The GitHub
example is a retrospective offline experiment. It does not establish a second
live deployment or independent adoption.
