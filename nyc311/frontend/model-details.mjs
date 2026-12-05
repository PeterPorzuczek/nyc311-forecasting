// Describe saved evidence; never re-rank candidates or infer absent diagnostics.
const algorithms = {
 seasonal_naive: ['Seasonal naive · previous matching weekday', 'Statistical baseline', 'Uses the most recent available matching weekday for each borough and category.'],
 weekday_mean4: ['Weekday average · up to 4 previous matching weekdays', 'Statistical baseline', 'Averages up to four available matching weekdays for each borough and category.'],
 catboost_mae: ['CatBoost · MAE loss', 'Gradient-boosted decision trees', 'A shared count model trained with absolute-error loss; targets the conditional median.'],
 catboost_poisson: ['CatBoost · Poisson loss', 'Gradient-boosted decision trees', 'A shared count model trained with Poisson loss; targets the conditional mean.'],
};
const finite = value => typeof value === 'number' && Number.isFinite(value) && value >= 0;
const numeric = value => finite(value) ? new Intl.NumberFormat('en-US', {maximumFractionDigits:2}).format(value) : 'N/A';
const percent = value => finite(value) ? `${numeric(value * 100)}%` : null;
const relativeMethod = (id,transform) => id==='catboost_mae' && transform==='weekday_relative_residual';
const modelName = (id,transform) => relativeMethod(id,transform) ? 'CatBoost · MAE · relative weekday correction'
 : algorithms[id]?.[0] || id || 'Model not recorded';
const recordedAt=value=>{
 if (!value) return 'Not recorded';
 const date=new Date(String(value).replace(' ','T'));
 return Number.isNaN(date.getTime()) ? 'Not recorded' : new Intl.DateTimeFormat('en-US',{
  month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit',timeZone:'America/New_York'}).format(date);
};

export function modelDetails(run) {
 const selection=run.selection || {}, audit=run.model_audit || {};
 const id=selection.selected_model || run.selected_model || null;
 const [,kind,standardDescription]=algorithms[id] || [modelName(id),'Algorithm details unavailable',''];
 const transform=audit.model?.target_transform;
 const name=modelName(id,transform);
 const description=relativeMethod(id,transform)
  ? 'Learns a relative correction to the four-week weekday average. Training weights preserve absolute-count error; targets the conditional median.'
  : standardDescription;
 const threshold=percent(selection.minimal_gain);
 const reasonCode=selection.selection_reason || run.selection_reason;
 const shortHistory=reasonCode==='insufficient_history_for_full_validation';
 const frozen=reasonCode==='frozen_development_MAE_and_passed_holdout_gate';
 const reasons={
  lowest_selection_MAE:'This model had the lowest selection MAE among the successful candidates. Saved tie-breaking rules resolve equal scores.',
  catboost_gain_below_threshold:`CatBoost’s improvement was below ${threshold || 'the required threshold'}, so the best valid baseline was retained.`,
  insufficient_history_for_full_validation:'There was not enough history for full validation. The previous matching weekday baseline was used.',
  frozen_development_MAE_and_passed_holdout_gate:'The candidate was selected on a frozen development period and then passed a separate holdout promotion gate.',
 };
 const reason=reasons[reasonCode] || (reasonCode ? `Saved selection reason: ${reasonCode}` : 'The selection reason was not recorded for this publication.');
 let rule=threshold ? `CatBoost must improve selection MAE by at least ${threshold} over the best valid baseline. Lower MAE is better.` : 'The minimum improvement threshold was not recorded.';
 if (shortHistory) rule='Full candidate validation and the improvement gate were skipped because history was too short.';
 else if (frozen) rule=`The frozen candidate must improve development MAE${threshold ? ` by at least ${threshold}` : ' by the recorded threshold'} over the designated incumbent: ${modelName(selection.baseline)}. Promotion also requires strictly lower holdout MAE than that incumbent.`;
 const source=audit.selection_run_id || run.selection_run_id;
 const reused=typeof audit.reused==='boolean' ? audit.reused : source && run.run_id ? source!==run.run_id : null;
 const reuse=reused===true ? `Reused model and selection from ${source}. Candidates were not compared again for this publication.`
  : reused===false ? `Selected for this run: ${source || run.run_id}.` : 'The model selection origin was not recorded.';
 const order=Array.isArray(selection.tie_break_rule) ? selection.tie_break_rule : [];
 const candidates=[...(audit.candidates || [])].sort((a,b)=>{
  const rank=id=>order.includes(id) ? order.indexOf(id) : order.length;
  return rank(a.candidate)-rank(b.candidate) || String(a.candidate).localeCompare(String(b.candidate));
 }).map(candidate=>({
  id:candidate.candidate, name:modelName(candidate.candidate,candidate.target_transform), score:candidate.status==='ok' ? numeric(candidate.mae) : 'N/A',
  outcome:candidate.status==='failed' ? 'Validation failed' : candidate.status==='not_evaluated'
   ? candidate.candidate===id ? 'Selected · validation skipped' : 'Not evaluated'
   : candidate.status==='ok' ? !id ? 'Evaluated · selection unknown' : candidate.candidate===id ? 'Selected' : 'Not selected' : 'Status not recorded',
 }));
 const validation=audit.validation;
 const validationText=validation ? `${validation.fold_count} chronological folds · ${validation.days} selection days · ${validation.from} to ${validation.through}.`
  : 'The selection period was not recorded or full validation was not performed.';
 const holdout=audit.holdout;
 let holdoutText='Holdout evaluation was not recorded.';
 if (holdout?.status==='not_applicable') holdoutText='Holdout evaluation was not performed because there was insufficient history.';
 else if (finite(holdout?.mae)) {
  holdoutText=`Separate holdout MAE: ${numeric(holdout.mae)}${finite(holdout.days) ? ` · ${holdout.days} days` : ''}.`;
  if (selection.holdout_used_for_promotion_gate===true) holdoutText+=' Used for the separate promotion gate after development selection.';
  else if (selection.holdout_used_for_selection===false) holdoutText+=' This period was not used to select the model.';
  else if (selection.holdout_used_for_selection===true) holdoutText+=' Recorded as used for selection.';
 }
 const model=audit.model || {};
 const facts=[['Selection run',source || 'Not recorded'], ['Selected at (New York)',recordedAt(model.selection_date)], ['Model ID',run.model_id || 'Not recorded'],
  ['Training history',model.trained_from && model.trained_through ? `${model.trained_from} to ${model.trained_through}` : 'Not recorded'],
  [shortHistory ? 'Fallback method' : frozen ? 'Development incumbent' : 'Best validation baseline',
   selection.baseline ? `${modelName(selection.baseline)}${shortHistory ? '' : ` · MAE ${numeric(selection.baseline_mae)}`}` : 'Not recorded']];
 if (finite(selection.improvement_over_baseline)) facts.push(['Selected model improvement',percent(selection.improvement_over_baseline)]);
 if (model.validation_mode==='retrospective_reconstructed') facts.push(['Validation setup','Retrospective reconstruction with the configured data-availability lag.']);
 if (selection.fallback_reason) facts.push(['Fallback',selection.fallback_reason==='catboost_candidate_failed' ? 'CatBoost validation failed; a valid baseline was used.'
  : selection.fallback_reason==='short_history' ? 'Insufficient history for full validation.' : selection.fallback_reason]);
 if (audit.metadata_status==='inconsistent') facts.push(['Model metadata','Unavailable: the stored model and publication selection references disagree.']);
 return {id,name,kind,description,reason,rule,reuse,candidates,validation:validationText,holdout:holdoutText,facts};
}
