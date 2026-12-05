import test from 'node:test';
import assert from 'node:assert/strict';
import { modelDetails } from '../nyc311/frontend/model-details.mjs';

const run = {run_id:'forecast-new', selected_model:'weekday_mean4', selection_run_id:'selection-old',
 selection:{selected_model:'weekday_mean4', selection_reason:'lowest_selection_MAE', baseline:'weekday_mean4', baseline_mae:10,
 minimal_gain:0.02, improvement_over_baseline:0, holdout_used_for_selection:false, tie_break_rule:['seasonal_naive','weekday_mean4','catboost_mae']},
 model_audit:{selection_run_id:'selection-old', reused:true, model:{trained_from:'2026-05-25', trained_through:'2026-11-23'},
 validation:{fold_count:2, days:4, from:'2026-11-01', through:'2026-11-04'},
 holdout:{status:'ok',mae:12,days:2}, candidates:[
 {candidate:'weekday_mean4',status:'ok',mae:10},{candidate:'catboost_mae',status:'ok',mae:11}]}};

test('names the actual baseline and CatBoost candidate without implying CatBoost won',()=>{
 const view=modelDetails(run);
 assert.equal(view.name,'Weekday average · up to 4 previous matching weekdays');
 assert.equal(view.id,'weekday_mean4');
 assert.match(view.reason,/lowest.*MAE/i);
 assert.match(view.rule,/2%/);
 assert.match(view.reuse,/Reused/);
 assert.match(view.reuse,/selection-old/);
 assert.deepEqual(view.candidates.map(c=>c.outcome),['Selected','Not selected']);
 assert.match(view.candidates[1].name,/CatBoost.*MAE/);
 assert.match(view.holdout,/not used to select/i);
});

test('explains threshold fallback using the stored decision, not rounded display rankings',()=>{
 const view=modelDetails({...run,selection:{...run.selection, selection_reason:'catboost_gain_below_threshold'}});
 assert.match(view.reason,/below.*2%/);
});

test('shows a selected CatBoost model and separates its held-out promotion gate',()=>{
 const selected=structuredClone(run);
 selected.selection={...selected.selection,selected_model:'catboost_mae',selection_reason:'frozen_development_MAE_and_passed_holdout_gate',
 holdout_used_for_promotion_gate:true,improvement_over_baseline:0.05};
 selected.selected_model='catboost_mae';
 selected.model_audit.reused=false;
 const view=modelDetails(selected);
 assert.equal(view.name,'CatBoost · MAE loss');
 assert.match(view.reason,/frozen.*development/i);
 assert.match(view.holdout,/promotion gate/i);
 assert.match(view.reuse,/Selected for this run/);
});

test('short history and failed candidates do not display fabricated scores',()=>{
 const selected=structuredClone(run);
 selected.selection={selected_model:'seasonal_naive',selection_reason:'insufficient_history_for_full_validation',fallback_reason:'short_history'};
 selected.model_audit.candidates=[{candidate:'seasonal_naive',status:'not_evaluated',mae:null},{candidate:'catboost_mae',status:'failed',mae:null}];
 selected.model_audit.holdout={status:'not_applicable',mae:null};
 const view=modelDetails(selected);
 assert.match(view.reason,/history/i);
 assert.equal(view.candidates.find(c=>c.id==='seasonal_naive').score,'N/A');
 assert.equal(view.candidates.find(c=>c.id==='seasonal_naive').outcome,'Selected · validation skipped');
 assert.equal(view.candidates.find(c=>c.id==='catboost_mae').outcome,'Validation failed');
 assert.match(view.holdout,/not performed/i);
});

test('legacy records retain identity but explicitly report missing decision evidence',()=>{
 const view=modelDetails({run_id:'legacy',selected_model:'catboost_poisson'});
 assert.equal(view.name,'CatBoost · Poisson loss');
 assert.match(view.reason,/not recorded/i);
 assert.match(view.reuse,/not recorded/i);
 assert.deepEqual(view.candidates,[]);
 assert.match(view.holdout,/not recorded/i);
 assert.equal(modelDetails({selection:{selected_model:'<unknown>'}}).id,'<unknown>');
});

test('partial publications use the saved top-level reason and do not invent a winner',()=>{
 const view=modelDetails({selection_reason:'lowest_selection_MAE',model_audit:{candidates:[{candidate:'catboost_mae',status:'ok',mae:10}]}});
 assert.match(view.reason,/lowest selection MAE/);
 assert.equal(view.candidates[0].outcome,'Evaluated · selection unknown');
});

test('short-history fallback does not imply a validation comparison or applied threshold',()=>{
 const selected=structuredClone(run);
 selected.selection={...selected.selection,selected_model:'seasonal_naive',baseline:'seasonal_naive',selection_reason:'insufficient_history_for_full_validation'};
 const view=modelDetails(selected);
 assert.match(view.rule,/validation.*skipped/i);
 assert.doesNotMatch(view.rule,/2%/);
 assert.ok(view.facts.some(([label])=>label==='Fallback method'));
 assert.ok(!view.facts.some(([label])=>label==='Best validation baseline'));
});

test('frozen tuning names the designated incumbent and both promotion requirements',()=>{
 const selected=structuredClone(run);
 selected.selection={...selected.selection,selected_model:'catboost_mae',selection_reason:'frozen_development_MAE_and_passed_holdout_gate',holdout_used_for_promotion_gate:true};
 const view=modelDetails(selected);
 assert.match(view.rule,/designated incumbent/);
 assert.match(view.rule,/strictly lower holdout MAE/);
 assert.doesNotMatch(view.rule,/best valid baseline/);
 assert.ok(view.facts.some(([label])=>label==='Development incumbent'));
});

test('describes the saved relative candidate while preserving a baseline winner',()=>{
 const relative=structuredClone(run);
 relative.model_audit.candidates[1].target_transform='weekday_relative_residual';
 const view=modelDetails(relative);
 assert.match(view.candidates[1].name,/relative weekday correction/i);
 assert.equal(view.candidates[1].outcome,'Not selected');
 assert.equal(view.id,'weekday_mean4');
 assert.match(view.rule,/2%/);
});

test('explains relative correction only when recorded for the selected CatBoost',()=>{
 const selected=structuredClone(run);
 selected.selection.selected_model='catboost_mae';
 selected.model_audit.model.target_transform='weekday_relative_residual';
 const view=modelDetails(selected);
 assert.match(view.name,/relative weekday correction/i);
 assert.match(view.description,/relative correction/i);
 delete selected.model_audit.model.target_transform;
 assert.doesNotMatch(modelDetails(selected).description,/relative correction/i);
});
