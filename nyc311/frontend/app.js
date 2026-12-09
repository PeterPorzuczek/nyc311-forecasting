import { aggregateRows, difference, findComparisons, historicalDates, scopeRows, selectPublication, previousPublication } from './outlook.mjs';
import { boroughNames, categories as mapCategories, categoriesForRun, completeRows, measure, otherLast } from './map-model.mjs';
import { forecastHeading, errorBand, checkedError } from './forecast-context.mjs';
import { mountForecastMap } from './forecast-map.mjs';
import { mountCalendar } from './calendar.mjs';
import { parseRoute, routePath } from './routes.mjs';
import { modelDetails } from './model-details.mjs';
import { categoryLabel } from './category-icons.mjs';
import { observationStatus } from './observation-status.mjs';

const root = document.getElementById('forecast-app');
const $ = selector => root.querySelector(selector);
const categoryNames = Object.fromEntries(mapCategories.map(item => [item.key, item.name]));
const state = { mode: 'tomorrow', borough: '', category: '', date: null, version: null };
const initialRoute = parseRoute(location.pathname, location.search);
let routeError = initialRoute.error || null;
if (!routeError) Object.assign(state, initialRoute);
try {
  const saved = localStorage.getItem('nyc311.borough');
  if (initialRoute.rootEntry && !new URLSearchParams(location.search).has('borough') && Object.hasOwn(boroughNames, saved)) state.borough = saved;
} catch { /* Browsing with storage disabled still works. */ }
let calendar = null;
let activeRequest = null;
let calendarRequest = null;
let cachedRuns = new Map();
let cachedAccuracy = new Map();
let lastRefresh = 0;
let midnightTimer = null;
const calendarExpired = () => calendar && Date.now() >= Date.parse(calendar.refresh_at);
const number = value => value == null ? 'N/A' : Number(value).toLocaleString('en-US', { maximumFractionDigits: 0 });
const decimal = value => value == null ? 'N/A' : Number(value).toLocaleString('en-US', { maximumFractionDigits: 2 });
const dateObject = date => new Date(`${date}T12:00:00Z`);
const dateLabel = date => new Intl.DateTimeFormat('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(dateObject(date));
const forecastDateLabel = date => new Intl.DateTimeFormat('en-US', { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(dateObject(date));
const weekName = date => new Intl.DateTimeFormat('en-US', { weekday: 'long', timeZone: 'UTC' }).format(dateObject(date));
const shortDate = date => new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }).format(dateObject(date));
const issuedLabel = value => {
  const date = new Date(String(value).replace(' ', 'T'));
  return Number.isNaN(date.getTime()) ? 'Unknown publication time' : new Intl.DateTimeFormat('en-US', {
    month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: calendar.timezone,
  }).format(date);
};
const make = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
function defaultHistoryDate() {
  if (!calendar || state.date) return;
  const dates = historicalDates(calendar);
  state.date = dates.find(date => date < calendar.today) || dates.find(date => date === calendar.today) || dates[0] || null;
}
function syncRoute(replace = false) {
  if (routeError) return;
  const path = routePath(state);
  if (location.pathname + location.search !== path) window.history[replace ? 'replaceState' : 'pushState'](null, '', path);
}
function navigate(patch) {
  routeError = null;Object.assign(state, patch);
  if (state.mode === 'history') defaultHistoryDate();
  syncRoute();loadView();
}
function chooseBorough(borough) {
  if (!Object.hasOwn(boroughNames, borough)) return;
  try { localStorage.setItem('nyc311.borough', borough); } catch { /* Optional preference. */ }
  navigate({borough});
}
const forecastMap = mountForecastMap($('#forecast-map'), {
  onBorough: chooseBorough,
  onCategory: category => {
    if (category && !mapCategories.some(item => item.key === category)) return;
    navigate({category});
  },
});
const datePicker = mountCalendar($('.outlook-calendar-picker'), {
  onSelect: date => navigate({mode:'history', date, version:null}),
});
$('.outlook-history-map').addEventListener('toggle', () => {
  if ($('.outlook-history-map').open) forecastMap.resize();
});

function deltaLabel(diff) {
  if (!diff) return 'No checked comparison';
  if (diff.delta === 0) return 'No change expected';
  if (diff.percent == null) return `${diff.delta > 0 ? '+' : ''}${number(diff.delta)} requests`;
  return `${diff.percent > 0 ? '+' : ''}${diff.percent.toFixed(1)}% expected`;
}

function statusMessage(text, error = false, retry = false) {
  $('.outlook-load-status').textContent = text;
  $('.outlook-load-status').classList.toggle('outlook-error', error);
  $('.outlook-retry').hidden = !retry;
}

async function getJSON(url, signal) {
  const controller = new AbortController();
  let timedOut = false;
  const abort = () => controller.abort();
  signal?.throwIfAborted();
  signal?.addEventListener('abort', abort, { once: true });
  const timer = setTimeout(() => { timedOut = true; controller.abort(); }, 20000);
  try {
    const response = await fetch(url, { signal: controller.signal, cache: 'no-store' });
    if (!response.ok) throw new Error('Results unavailable');
    return await response.json();
  } catch (error) {
    if (timedOut) throw new Error('The server took too long to respond.');
    throw error;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', abort);
  }
}

async function loadRun(runId, signal) {
  if (cachedRuns.has(runId)) return cachedRuns.get(runId);
  const data = await getJSON(`/api/prediction-results?${new URLSearchParams({ run_id: runId })}`, signal);
  signal?.throwIfAborted();
  const run = data.find(item => item.run_id === runId);
  if (!run || !Array.isArray(run.forecasts) || !run.forecasts.length) throw new Error('This forecast is not available.');
  cachedRuns.set(runId, run);
  return run;
}

function renderControls() {
  root.querySelectorAll('[data-mode]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.mode === state.mode)));
  $('.outlook-borough').value = state.borough;
  $('.outlook-toolbar').hidden = state.mode !== 'history';
  $('.outlook-date-nav').hidden = state.mode !== 'history';
  const dates = calendar ? historicalDates(calendar) : [];
  datePicker.update({ dates, selectedDate: state.date, tomorrow: calendar?.tomorrow });
  if (state.mode !== 'history') datePicker.close();
  const index = dates.indexOf(state.date);
  $('.outlook-prev').disabled = index < 0 || index >= dates.length - 1;
  $('.outlook-next').disabled = index <= 0;
}

function renderTable(table, headings, rows, numeric = [1, 2]) {
  const head = table.querySelector('thead') || table.createTHead();
  const body = table.querySelector('tbody') || table.createTBody();
  head.setAttribute('role', 'rowgroup');body.setAttribute('role', 'rowgroup');
  const header = make('tr');header.setAttribute('role', 'row');
  for (const text of headings) {
    const th = make('th', text);th.scope = 'col';th.setAttribute('role', 'columnheader');header.append(th);
  }
  head.replaceChildren(header);
  body.replaceChildren(...rows.map(values => {
    const row = make('tr');row.setAttribute('role', 'row');
    values.forEach((value, index) => {
      const cell = make('td');cell.setAttribute('role', 'cell');
      if (numeric.includes(index)) {
        const label = make('span', headings[index], 'outlook-cell-label');label.setAttribute('aria-hidden', 'true');cell.append(label);
      }
      const content = make('span', null, 'outlook-cell-value');
      if (value instanceof Node) content.append(value);else content.textContent = value;
      cell.append(content);row.append(cell);
    });
    return row;
  }));
}

function renderObservationNotice(container, observation) {
  container.hidden = !observation;
  container.replaceChildren();
  if (!observation) return;
  const reasons = make('ul');
  reasons.append(...observation.reasons.map(text => make('li', text)));
  container.append(make('h3', 'Provisional: why these counts are waiting'), reasons,
    make('p', observation.lastChecked ? `Saved source check: ${observation.lastChecked}.` : 'Saved source check time is unavailable.'),
    make('p', observation.nextCheck ? `Next scheduled recheck cycle: ${observation.nextCheck}.` : 'The next scheduled recheck time is unavailable.', 'outlook-observation-next'));
  if (observation.pendingCycle) container.append(make('p', `The scheduled cycle starting ${observation.previousCheck} is not reflected in these saved observations yet. Its results may appear before the next cycle.`));
  container.append(make('p', 'Checks follow source collection, so results appear later than the cycle start. Counts enter forecast accuracy only after all admission checks pass.'));
}

function observationCell(rows, noticeId) {
  const observation = observationStatus(rows, calendar.observation_schedule);
  if (!observation) return 'Provisional: check details unavailable';
  const cell = make('div', null, 'outlook-observation-cell');
  cell.append(make('strong', 'Provisional'), make('span', observation.shortReason));
  const link = make('a', 'Why and next check');
  link.href = `#${noticeId}`;
  cell.append(link);
  return cell;
}

function render(run, comparisons = [], comparisonState = 'ready') {
  const future = state.mode === 'tomorrow';
  const previous = future && run.target_date !== calendar.tomorrow;
  const filterRows = rows => rows.filter(row => !state.category || row.complaint_type_group === state.category);
  const target = run.target_date;
  const heading = forecastHeading(target, calendar);
  const band = errorBand(run, state.borough, state.category);
  const rangeText = band ? `Indicative range: ${number(band.lower)} to ${number(band.upper)}` : 'Point estimate · uncertainty range unavailable';
  const rangeNote = band
    ? `This range uses the 80th percentile of absolute errors from ${band.days} reconstructed holdout days (${band.from} to ${band.through}), aggregated for this selection. Test horizon: ${band.horizon} days from available data; this forecast: ${run.effective_horizon_days} days. It describes historical errors, not a guaranteed 80% probability for this date. Longer data delays, holidays and changes in demand can fall outside it.`
    : 'This is an estimate, not an exact future count. A range is shown only when at least 20 complete holdout days are saved for this model and selection. A percentage error alone cannot supply that range.';
  const groups = filterRows(scopeRows({ forecasts: completeRows(run) }, state.borough));
  const observedRows = filterRows(scopeRows(run, state.borough));
  const observation = observationStatus(observedRows, calendar.observation_schedule);
  const totals = aggregateRows(groups);
  totals.forecast = measure(run, state.borough, state.category);
  const reference = comparisons[0];
  const referenceRows = reference ? filterRows(scopeRows(reference, state.borough)) : null;
  const referenceTotals = referenceRows ? aggregateRows(referenceRows) : null;
  if (future && referenceTotals) referenceTotals.observed = measure(reference, state.borough, state.category, 'observed_count');
  const referenceDate = reference?.target_date;
  const oneWeek = referenceDate && dateObject(target) - dateObject(referenceDate) === 7 * 86400000;
  const referencePrefix = comparisonState === 'partial' ? 'Available checked' : oneWeek ? 'Last' : 'Previous checked';
  const referenceLabel = referenceDate ? `${referencePrefix} ${weekName(target)} · ${dateLabel(referenceDate)}` : `Previous checked ${weekName(target)}`;
  $('.outlook-view').hidden = false;
  $('.outlook-classic').hidden = future;
  const mapRoot = $('#forecast-map'), historyMap = $('.outlook-history-map');
  const mapContainer = future ? $('.outlook-tomorrow-map') : historyMap;
  if (mapRoot.parentElement !== mapContainer) {
    mapContainer.append(mapRoot);
    if (!future) historyMap.open = true;
  }
  historyMap.hidden = future;
  if (future) historyMap.open = false;
  mapRoot.hidden = false;
  mapRoot.setAttribute('aria-label', future ? `${heading} map for ${dateLabel(target)}` : 'Historical forecast map');
  $('.outlook-history-map-title').textContent = `Forecast map · ${dateLabel(target)}${state.category ? ` · ${categoryNames[state.category]}` : ''}`;
  $('.outlook-period').textContent = heading;
  $('.outlook-date-label').textContent = dateLabel(target);
  $('.outlook-total').textContent = number(totals.forecast);
  $('.outlook-total-label').textContent = `${state.category ? categoryNames[state.category].toLowerCase() : 'requests'} forecast for ${boroughNames[state.borough]}`;
  $('.outlook-range').textContent = rangeText;$('.outlook-range-note').textContent = rangeNote;
  $('.outlook-issued').textContent = `Published ${issuedLabel(run.issued_at)} · ${calendar.timezone}`;
  $('.outlook-context-label').textContent = future ? referenceLabel : `Observed · ${dateLabel(target)}`;
  $('.outlook-context-value').textContent = number(future ? referenceTotals?.observed : totals.observed);
  const diff = difference(totals.forecast, referenceTotals?.observed);
  $('.outlook-context-note').textContent = future
    ? comparisonState === 'loading' ? 'Loading checked historical observations…'
      : comparisonState === 'error' ? 'Historical comparison is unavailable. The forecast remains available.'
        : diff ? `${deltaLabel(diff)} · ${diff.delta >= 0 ? '+' : ''}${number(diff.delta)} requests versus checked observations${comparisonState === 'partial' ? ' · Some historical dates unavailable.' : ''}`
          : 'Comparable checked observations are not available.'
    : totals.status === 'admitted' ? 'Source observations passed admission checks.'
      : totals.status === 'provisional' ? `Provisional: ${observation?.shortReason || 'check details unavailable'}.` : 'Source observations are not available yet.';
  $('.outlook-status').dataset.status = totals.status;
  $('.outlook-status').textContent = future ? 'Historical comparison uses checked actual counts from a matching weekday.'
    : totals.status === 'admitted' ? 'Forecast and observed counts below refer to the same day.'
      : totals.status === 'provisional' ? 'Provisional observations. See the saved checks and next scheduled cycle below.'
        : 'Forecast available. Observed counts will appear when source data arrives.';
  renderObservationNotice($('#outlook-observation-info'), future ? null : observation);
  renderObservationNotice($('#outlook-full-observation-info'), observationStatus(run.forecasts, calendar.observation_schedule));
  forecastMap.update({ run, borough: state.borough, category: state.category, mode: previous ? 'previous' : state.mode,
    heading, rangeText, rangeNote,
    dateContext: `Latest published result. Tomorrow’s forecast will appear after the scheduled checks.`,
    dateLabel: forecastDateLabel(target), issuedLabel: $('.outlook-issued').textContent,
    referenceLabel: future ? referenceLabel : `Observed · ${dateLabel(target)}`,
    referenceValue: future ? reference ? measure(reference, state.borough, state.category, 'observed_count') : null : totals.observed,
    comparisonNote: $('.outlook-context-note').textContent });

  const categories = [...new Set(groups.map(g => g.complaint_type_group))].map(key => ({
    key, ...aggregateRows(groups.filter(g => g.complaint_type_group === key)), forecast: measure(run, state.borough, key),
  })).sort((a, b) => otherLast(a.key, b.key) || b.forecast - a.forecast);
  $('.outlook-scope').textContent = `${boroughNames[state.borough]} · ${categories.length} ${categories.length === 1 ? 'category' : 'categories'}`;
  $('.outlook-category-reset').hidden = !state.category;
  $('.outlook-category-reset').textContent = state.category ? `${categoryNames[state.category]} × · Show all` : '';
  const headings = future ? ['Category', previous ? shortDate(target) : 'Tomorrow', referenceDate ? `${shortDate(referenceDate)} · observed` : 'Previous weekday', 'Expected change']
    : ['Category', 'Forecast', 'Observed', 'Data status'];
  renderTable($('.outlook-category-panel table'), headings, categories.map(category => {
    const previous = referenceRows ? aggregateRows(referenceRows.filter(g => g.complaint_type_group === category.key)) : null;
    return [categoryLabel(category.key), number(category.forecast), number(future ? previous?.observed : category.observed),
      future ? comparisonState === 'loading' ? 'Loading history…' : deltaLabel(difference(category.forecast, previous?.observed))
        : category.status === 'admitted' ? 'Checked observations' : category.status === 'provisional'
          ? observationCell(observedRows.filter(row => row.complaint_type_group === category.key), 'outlook-observation-info') : 'Awaiting data'];
  }));

  $('.outlook-context-details').hidden = !future;
  $('.outlook-weekday-title').textContent = `Same weekday history · ${comparisons.length} checked ${weekName(target)}${comparisons.length === 1 ? '' : 's'}${future && state.category ? ` · ${categoryNames[state.category]}` : ''}`;
  const history = [...comparisons].reverse().map(previous => {
    const row = make('div', null, 'outlook-weekday-row');
    row.append(make('span', `${dateLabel(previous.target_date)} · observed`), make('strong', number(measure(previous, state.borough, future ? state.category : '', 'observed_count'))));
    return row;
  });
  const forecastRow = make('div', null, 'outlook-weekday-row');
  forecastRow.append(make('span', `${dateLabel(target)} · forecast`), make('strong', number(totals.forecast)));
  $('.outlook-weekday-rows').replaceChildren(...history, forecastRow);
  $('.outlook-weekday-note').textContent = comparisonState === 'error' ? 'Unable to load historical observations. Use Try again to refresh.'
    : comparisonState === 'partial' ? 'Some comparison dates could not be loaded; showing checked dates available now. Use Try again to refresh.'
      : 'Up to four published matching weekdays with checked observations and matching category coverage.';

  const full = $('.outlook-full-results');
  if (full.dataset.date !== target) { full.open = false;full.dataset.date = target; }
  $('.outlook-full-title').textContent = `Full results · ${dateLabel(target)} · all boroughs`;
  const compareText = (a, b) => String(a ?? '').localeCompare(String(b ?? ''));
  const byBoroughCategory = (a, b) => compareText(a.borough, b.borough)
    || otherLast(a.complaint_type_group, b.complaint_type_group) || compareText(a.complaint_type_group, b.complaint_type_group);
  const ordered = completeRows(run).sort(byBoroughCategory);
  $('.outlook-full-note').textContent = `Forecast and observed counts for ${dateLabel(target)} · ${ordered.length} borough/category rows.${ordered.some(row => row.y_pred == null) ? ' Some forecast counts are missing or invalid and are shown as unavailable.' : ''}`;
  renderTable($('.outlook-full-table'), ['Borough', 'Category', 'Forecast requests', 'Observed requests', 'Data status'], ordered.map(group => [
    group.borough, categoryLabel(group.complaint_type_group, group.complaint_type_group), number(group.y_pred), number(group.observed_count),
    group.label_status === 'admitted' ? 'Admitted for evaluation' : group.label_status === 'provisional'
      ? observationCell(run.forecasts.filter(row => row.borough === group.borough && row.complaint_type_group === group.complaint_type_group), 'outlook-full-observation-info') : 'Awaiting data',
  ]), [2, 3]);
  $('.outlook-full-table').setAttribute('aria-label', `Full forecast results for ${target}, all boroughs`);

  const versions = calendar.runs.filter(item => item.target_date === target);
  $('.outlook-version').hidden = previous || versions.length < 2;
  $('.outlook-version select').replaceChildren(...versions.map(version => {
    const option = make('option', `${issuedLabel(version.issued_at)} · ${version.run_id}`);option.value = version.run_id;return option;
  }));
  $('.outlook-version select').value = run.run_id;
  const detail = modelDetails(run);
  const info = [make('h3', detail.name, 'outlook-model-name'), make('p', `${detail.kind} · ${detail.id || 'Unknown identifier'}`, 'outlook-model-kind')];
  if (detail.description) info.push(make('p', detail.description));
  info.push(make('p', 'This record describes the published model across all boroughs and categories; view filters do not change its selection evidence.', 'outlook-model-scope'));
  info.push(make('h4', 'Saved selection record'));
  const decision = make('ol', null, 'outlook-decision-log');
  for (const line of [detail.rule, detail.validation, detail.reason, detail.reuse]) decision.append(make('li', line));
  info.push(decision);
  if (detail.candidates.length) {
    const comparison = make('table', null, 'outlook-model-comparison');
    comparison.setAttribute('role', 'table');comparison.setAttribute('aria-label', 'Saved model candidate comparison');
    renderTable(comparison, ['Algorithm', 'Selection MAE', 'Outcome'], detail.candidates.map(item => [item.name, item.score, item.outcome]), [1, 2]);
    info.push(comparison, make('p', 'MAE is the mean absolute error per required borough/category/day row. Displayed scores are rounded; the saved decision is preserved.'));
  } else info.push(make('p', 'Candidate comparison was not recorded for this publication.'));
  info.push(make('p', detail.holdout, 'outlook-holdout-note'));
  const facts = make('dl', null, 'outlook-model-facts');
  for (const [label, value] of detail.facts) facts.append(make('dt', label), make('dd', value));
  info.push(facts, make('h4', 'Publication'), make('p', `Run: ${run.run_id}`),
    make('p', `Published: ${issuedLabel(run.issued_at)} · ${calendar.timezone} · ${run.purpose || 'Purpose not recorded'}`),
    make('p', `Data through: ${run.data_through_date || 'Not recorded'} · Horizon from available data: ${run.effective_horizon_days == null ? 'Not recorded' : `${run.effective_horizon_days} days`}`));
  if (run.actual_status === 'admitted') info.push(make('p', `All borough/category rows: MAE ${decimal(run.actual_metrics?.mae)} requests per row · WAPE: ${run.actual_metrics?.wape == null ? 'N/A' : decimal(run.actual_metrics.wape * 100) + '%'}`));
  $('.outlook-model-info').replaceChildren(...info);
  const diagnostics = [...(run.diagnostics || [])].sort(byBoroughCategory);
  $('.outlook-diagnostic-details').hidden = !diagnostics.length;
  const diagnosticTable = make('table', null, 'outlook-full-table outlook-diagnostics');
  diagnosticTable.setAttribute('role', 'table');diagnosticTable.setAttribute('aria-label', `Request history diagnostics for ${target}`);
  renderTable(diagnosticTable, ['Borough', 'Category', 'Complete days', 'Zero-count days', '28-day mean', 'Mean shift'], diagnostics.map(item => [
    item.borough, categoryLabel(item.complaint_type_group, item.complaint_type_group), number(item.counts?.n), number(item.counts?.zero_days), decimal(item.stability?.recent_mean), decimal(item.stability?.mean_shift),
  ]), [2, 3, 4, 5]);
  $('.outlook-diagnostic-table').replaceChildren(diagnosticTable);
  $('.outlook-announcement').textContent = `${heading}, ${dateLabel(target)}, ${boroughNames[state.borough]}${state.category ? `, ${categoryNames[state.category]}` : ''}, ${number(totals.forecast)} forecast requests.`;
}

async function renderAccuracy(run, signal) {
  const scope = `${boroughNames[state.borough]} · ${state.category ? categoryNames[state.category] : 'All request types'}`;
  $('.outlook-accuracy-scope').textContent = scope;
  const selected = checkedError(run, state.borough, state.category);
  const fraction = value => value == null ? 'N/A' : `${(value * 100).toFixed(1)}%`;
  const signed = value => `${value > 0 ? '+' : ''}${number(value)}`;
  $('.outlook-selected-error').replaceChildren(make('span', `${dateLabel(run.target_date)} · selected publication`),
    make('strong', selected ? `${signed(selected.delta)} requests${selected.fraction == null ? '' : ` (${selected.fraction > 0 ? '+' : ''}${fraction(selected.fraction)})`}` : 'Awaiting checked observations'),
    make('p', selected ? `${number(selected.forecast)} forecast · ${number(selected.observed)} observed. ${selected.delta > 0 ? 'Forecast above' : selected.delta < 0 ? 'Forecast below' : 'Forecast equals'} the observed total. Group WAPE: ${fraction(selected.wape)}.` : 'Provisional counts are not used to score the forecast.'));
  $('.outlook-accuracy-summary').textContent = 'Loading checked forecast history…';
  $('.outlook-accuracy-days').replaceChildren();
  const query = new URLSearchParams({borough:state.borough, category:state.category,
    mapping:categoriesForRun(run).some(c=>c.key==='HEAT/HOT WATER')?'heat':'legacy'});
  const key = query.toString();
  try {
    const record = cachedAccuracy.get(key) || await getJSON(`/api/forecast-accuracy?${query}`, signal);
    signal.throwIfAborted();cachedAccuracy.set(key,record);
    const nodes=[];
    if (record.days) {
      const cards=make('div',null,'outlook-accuracy-metrics');
      for (const [label,value] of [['Checked days',number(record.days)],['Group WAPE',fraction(record.wape)],['MAE per group',`${decimal(record.mae)} requests`]]) {
        const card=make('div');card.append(make('span',label),make('strong',value));cards.append(card);
      }
      nodes.push(cards,make('p',`${dateLabel(record.from)} to ${dateLabel(record.through)}. ${record.days < 28 ? 'Early results: fewer than 28 checked days. ' : ''}${record.pending_days} dates still awaiting complete checked counts.${record.excluded_days ? ` ${record.excluded_days} dates use a different category coverage or do not include this type.` : ''}`));
      const recent=record.daily.slice(-7).reverse();
      const max=Math.max(...recent.map(day=>Math.abs(day.total_error)),1);
      $('.outlook-accuracy-days').replaceChildren(...recent.map(day=>{
        const button=make('button',null,'outlook-accuracy-day');button.type='button';
        button.append(make('span',shortDate(day.date)),make('strong',`${signed(day.total_error)} requests`));
        const bar=make('i');bar.setAttribute('aria-hidden','true');bar.style.setProperty('--error-width',`${Math.abs(day.total_error)/max*100}%`);button.append(bar);
        button.setAttribute('aria-label',`${dateLabel(day.date)}, forecast minus observed: ${signed(day.total_error)} requests. Open forecast.`);
        button.onclick=()=>navigate({mode:'history',date:day.date,version:day.run_id});return button;
      }));
      nodes.push(make('p','Recent checked dates · forecast minus observed. Select a date to inspect it.'));
    } else nodes.push(make('p','No complete checked days are available for this selection yet.'));
    $('.outlook-accuracy-summary').replaceChildren(...nodes);
  } catch (error) {
    if (signal.aborted) return;
    $('.outlook-accuracy-summary').textContent='The track record could not be loaded. The selected forecast remains available.';
    const retry=make('button','Retry accuracy');retry.type='button';retry.onclick=()=>renderAccuracy(run,signal);
    $('.outlook-accuracy-summary').append(retry);
  }
}

async function loadView() {
  if (calendarExpired()) { await refreshCalendar();return; }
  activeRequest?.abort();
  const request = new AbortController();activeRequest = request;
  root.setAttribute('aria-busy', 'false');
  renderControls();
  $('.outlook-publication').hidden = true;
  if (routeError) { $('.outlook-view').hidden = true;statusMessage(routeError, true);return; }
  if (!calendar) return;
  const requested = selectPublication(calendar, state.mode, state.date, state.version);
  const waiting = state.mode === 'tomorrow' && !state.version && !requested;
  const metadata = requested || (waiting ? previousPublication(calendar) : null);
  if (waiting) {
    $('.outlook-publication').hidden = false;
    $('.outlook-next-date').textContent = forecastDateLabel(calendar.tomorrow);
    $('.outlook-next-date').dateTime = calendar.tomorrow;
    $('.outlook-next-schedule').textContent = 'Collection starts today at 10:00 a.m. New York time.';
  }
  $('.outlook-view').hidden = true;
  if (!metadata) {
    if (waiting) { statusMessage('');return; }
    const target = state.mode === 'tomorrow' ? calendar.tomorrow : state.date;
    statusMessage(state.version ? `The requested forecast version is unavailable${target ? ` for ${dateLabel(target)}` : ''}.`
      : state.mode === 'tomorrow' ? `The forecast for tomorrow, ${dateLabel(calendar.tomorrow)}, has not been published yet.`
        : target ? `No published forecast is available for ${dateLabel(target)}.` : 'No published forecasts are available.', false, true);
    return;
  }
  statusMessage('Loading forecast…');
  root.setAttribute('aria-busy', 'true');
  try {
    const run = await loadRun(metadata.run_id, request.signal);
    if (request.signal.aborted) return;
    if (run.target_date !== metadata.target_date) throw new Error('The forecast date could not be verified.');
    const needsHistory = state.mode === 'tomorrow';
    render(run, [], needsHistory ? 'loading' : 'ready');
    statusMessage('');
    if (!needsHistory) await renderAccuracy(run, request.signal);
    if (needsHistory) {
      try {
        const comparisons = await findComparisons(calendar, run, state.borough, loadRun, request.signal, state.category);
        if (!request.signal.aborted) {
          render(run, comparisons.runs, comparisons.incomplete ? comparisons.runs.length ? 'partial' : 'error' : 'ready');
          if (comparisons.incomplete) statusMessage('Forecast loaded. Some historical dates could not be refreshed.', true, true);
        }
      } catch (error) {
        if (request.signal.aborted) return;
        render(run, [], 'error');statusMessage('Forecast loaded. Historical comparison could not be refreshed.', true, true);
      }
    }
  } catch (error) {
    if (request.signal.aborted) return;
    $('.outlook-view').hidden = true;
    statusMessage('Unable to load this forecast. Try again.', true, true);
  } finally {
    if (activeRequest === request) root.setAttribute('aria-busy', 'false');
  }
}

function invalidateCalendar() {
  activeRequest?.abort();calendar = null;cachedRuns = new Map();cachedAccuracy = new Map();
  clearTimeout(midnightTimer);renderControls();
  $('.outlook-view').hidden = true;$('.outlook-publication').hidden = true;root.setAttribute('aria-busy', 'false');
}

async function refreshCalendar() {
  calendarRequest?.abort();
  const request = new AbortController();calendarRequest = request;
  if (calendarExpired()) { datePicker.suspend();invalidateCalendar();statusMessage('Refreshing forecasts for the new day…'); }
  try {
    const result = await getJSON('/api/forecast-calendar', request.signal);
    if (request.signal.aborted) return;
    if (!Number.isFinite(Date.parse(result.refresh_at))) throw new Error('The calendar expiry is unavailable.');
    calendar = result;cachedRuns = new Map();cachedAccuracy = new Map();lastRefresh = Date.now();
    if (calendarExpired()) throw new Error('The calendar has expired.');
    clearTimeout(midnightTimer);
    midnightTimer = setTimeout(() => {
      datePicker.suspend();invalidateCalendar();statusMessage('Refreshing forecasts for the new day…');
      if (!document.hidden) refreshCalendar();
    }, Math.max(0, Date.parse(calendar.refresh_at) - Date.now()) + 50);
    defaultHistoryDate();
    if (selectPublication(calendar, state.mode, state.date, state.version) || (state.mode === 'tomorrow' && !state.version)) syncRoute(true);
    datePicker.resume();
    await loadView();
  } catch (error) {
    if (request.signal.aborted) return;
    const restorePickerFocus = datePicker.cancelPending();
    invalidateCalendar();statusMessage('Unable to refresh forecasts. Try again.', true, true);
    if (restorePickerFocus) $('.outlook-retry').focus({preventScroll:true});
  }
}

root.querySelectorAll('[data-mode]').forEach(button => button.onclick = () => {
  navigate({mode:button.dataset.mode,version:null});
});
$('.outlook-borough').onchange = event => chooseBorough(event.target.value);
$('.outlook-category-reset').onclick = () => navigate({category:''});
for (const [selector, step] of [['.outlook-prev', 1], ['.outlook-next', -1]]) $(selector).onclick = () => {
  const dates = historicalDates(calendar), date = dates[dates.indexOf(state.date) + step];
  if (date) navigate({date,version:null});
};
$('.outlook-version select').onchange = event => navigate({version:event.target.value});
window.addEventListener('popstate', () => {
  const route = parseRoute(location.pathname, location.search);
  routeError = route.error || null;
  if (!routeError) Object.assign(state, route);
  datePicker.close();
  if (calendar) { defaultHistoryDate();loadView(); } else refreshCalendar();
});
$('.outlook-retry').onclick = refreshCalendar;
$('.outlook-publication-refresh').onclick = refreshCalendar;
const refreshIfNeeded = () => { if (!document.hidden && (!calendar || calendarExpired() || Date.now() - lastRefresh > 60000)) refreshCalendar(); };
window.addEventListener('focus', refreshIfNeeded);
document.addEventListener('visibilitychange', refreshIfNeeded);
setInterval(refreshIfNeeded, 60000);
renderControls();refreshCalendar();
