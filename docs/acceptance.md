# Pokrycie 42 scenariuszy akceptacyjnych

Numery odpowiadają dostarczonemu promptowi. Testy integracyjne korzystają z
prawdziwego natywnego MongoDB standalone, a HTTP z deterministycznych fixture.
Wynik wykonania, interpreter i osobno niewykonane środowiska: `verification.md`.

| Nr | Scenariusz / sprawdzające testy |
|---|---|
| 1 | Dwukrotny backfill: test_empty_mature_days_snapshot_corrections_and_resume, test_full_native_cli_smoke |
| 2 | Overlap backfill/daily: test_daily_gap_reconciliation_old_closed_and_late_append |
| 3 | Dwie sprawy w tym samym czasie: test_identity_changes_removed_fields_and_history |
| 4 | Status i closed_date aktualizują sprawę: test_identity_changes_removed_fields_and_history |
| 5 | Usunięte pole znika: test_identity_changes_removed_fields_and_history |
| 6 | Descriptor/kategoria: test_identity_changes_removed_fields_and_history, test_empty_mature_days_snapshot_corrections_and_resume |
| 7 | Brak unique_key: test_identity_changes_removed_fields_and_history |
| 8 | A→B→A i retry: test_identity_changes_removed_fields_and_history, test_recover_every_journal_boundary |
| 9 | Wyłącznie techniczny timestamp: test_identity_changes_removed_fields_and_history |
| 10 | Remisy timestampów, tekstowy klucz: test_keyset_ties_and_text_order, test_update_stream_budget_and_older_closed |
| 11 | Zapis przed checkpointem: test_write_before_checkpoint_recovery, test_partial_ingestion_checkpoint_resume, test_update_checkpoint_repairs_watermark_after_crash |
| 12 | Przerwanie między historią/current: test_recover_every_journal_boundary (5 granic), test_checkpoint_before_coverage_recovery |
| 13 | Konflikt/utrata lease i stary writer: test_conflict_takeover_and_delayed_writer_cas, test_stale_observation_does_not_revert |
| 14 | Starsza zamknięta sprawa: test_daily_gap_reconciliation_old_closed_and_late_append, test_update_stream_budget_and_older_closed |
| 15 | Późne dopisanie: test_daily_gap_reconciliation_old_closed_and_late_append |
| 16 | Obiekt błędu, 429, 5xx, timeout, Mongo: test_objects_are_not_empty_pages, test_retry_429_5xx_timeout, test_permanent_4xx_and_timeout_exhaustion, test_cli_dates_mongo_failure_dry_run |
| 17 | Zero vs brak/dojrzałość: test_empty_mature_days_snapshot_corrections_and_resume, test_immature_incomplete_missing_are_not_zeros, test_maturity_requires_separated_reads |
| 18 | closed_date nie zmienia napływu: test_snapshot_status_changes_do_not_change_inflow |
| 19 | Korekta dnia/kategorii: test_empty_mature_days_snapshot_corrections_and_resume |
| 20 | Lagi/rolling bez przecieku i mieszania grup: test_calendar_lags_groups_and_no_future |
| 21 | Rzeczywisty observed_at: test_recover_every_journal_boundary, test_empty_mature_days_snapshot_corrections_and_resume |
| 22 | DST/północ: test_dst_midnight_and_horizon_contract |
| 23 | D=22, C=20, target=23: test_dst_midnight_and_horizon_contract, test_full_native_cli_smoke |
| 24 | Zamrożenie czasu/retry: test_empty_mature_days_snapshot_corrections_and_resume, test_dst_midnight_and_horizon_contract, test_snapshot_committed_report_retry_never_refetches, test_server_clock_blocks_late_atomic_publication |
| 25 | Foldy po całych datach: test_whole_date_folds_and_holdout |
| 26 | Korektor dostaje błędy OOF: test_hybrid_only_inner_oof_errors |
| 27 | d=1, poziom/wyrównanie: test_differenced_model_predicts_levels_across_gap, test_hybrid_only_inner_oof_errors |
| 28 | Wyłącznie przyszły target: test_full_native_cli_smoke |
| 29 | Skończone/nieujemne, skala XGBoost: test_poisson_predict_is_mean_not_log_or_exp, test_hybrid_only_inner_oof_errors |
| 30 | Zera/krótka historia/niezbieżność i grupy: test_zero_short_and_nonconverged_series, test_validation_all_groups_including_fallback, test_reuse_preserves_selection_lineage_and_new_run_history |
| 31 | Deterministyczny wybór/remis: test_deterministic_selection_threshold_and_metrics |
| 32 | Jawny fallback i błędy: test_validation_all_groups_including_fallback, test_reuse_preserves_selection_lineage_and_new_run_history |
| 33 | Zera/puste grupy/niedojrzałe etykiety: test_deterministic_selection_threshold_and_metrics, test_full_native_cli_smoke |
| 34 | Retry prognozy i nowy run: test_full_native_cli_smoke, test_reuse_preserves_selection_lineage_and_new_run_history |
| 35 | Rewizja etykiety zachowuje prognozę: test_revised_label_creates_evaluation_not_forecast_mutation |
| 36 | Roundtrip artefaktu: test_differenced_model_predicts_levels_across_gap, test_poisson_predict_is_mean_not_log_or_exp, test_reuse_preserves_selection_lineage_and_new_run_history; także runtime przed publikacją |
| 37 | Mongo failure → exit !=0: test_cli_dates_mongo_failure_dry_run |
| 38 | Błędna data/dzień: test_cli_dates_mongo_failure_dry_run, test_reporting_failure_preserves_primary_exception |
| 39 | Partial nie uruchamia modelowania: test_incomplete_ingestion_cannot_feed_transform, test_partial_ingestion_checkpoint_resume |
| 40 | Workspace/venv i osobny restart Mongo: test_full_native_cli_smoke, test_native_mongod_restart_persists_own_dbpath |
| 41 | Brak zależności przeglądarkowych: test_runtime_contracts, test_cli_dates_mongo_failure_dry_run |
| 42 | Pełny fixture HTTP → native Mongo → CLI → modele → forecast → diagnostyka → retry: test_full_native_cli_smoke |

Dodatkowo: test_test_database_guard, test_presentation_completed_only,
test_loop_and_out_of_range_rejected, test_update_time_type_and_cursor,
test_daily_requires_bootstrap_and_resume_parameter_match.
Także test_disjoint_backfill_never_skips_daily_gap sprawdza luki pomiędzy ręcznie
zaimportowanymi zakresami.

To pokrycie zachowania na małych fixture, nie test wydajności całego NYC311,
nie pomiar skuteczności modeli na rzeczywistych danych ani certyfikacja jobów
w działającym kontrolerze Jenkins.
