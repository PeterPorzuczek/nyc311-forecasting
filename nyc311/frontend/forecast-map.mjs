import { features } from './boroughs.mjs';
import { boroughNames, categories, categoriesForRun, measure } from './map-model.mjs';
import { categoryIcon, categoryLabel } from './category-icons.mjs';

const number = n => n == null ? 'N/A' : n.toLocaleString('en-US');
const percent = n => (100 * n).toFixed(1) + '%';
const svgNode = (tag, attributes = {}) => {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
};

export function mountForecastMap(root, { onBorough, onCategory }) {
  root.innerHTML = `
    <header class="at-date"><span>FORECAST FOR TOMORROW</span><h1><time class="at-date-label"></time></h1><div class="at-headline-count"></div><div class="at-headline-unit"></div><div class="at-headline-range"></div><p class="at-date-context"></p><details class="at-range-details"><summary>How to read this estimate</summary><p class="at-range-note"></p></details></header>
    <section class="at-explorer" aria-label="Geographic forecast and request types">
      <div class="at-mapbar"><div><h3>Where to expect requests</h3><p class="at-active-filter"></p></div><button type="button" class="at-back" hidden>← All NYC</button></div>
      <div class="at-filter-row"><div class="at-filter-controls"><label class="at-location-label">Location<select class="at-location-select" aria-label="Map location"></select></label><label class="at-type-label">Request type<span class="at-type-control"><span class="at-type-icon"></span><select class="at-type-select" aria-label="Request type"><option value="">All request types</option></select></span></label></div><div class="at-filter-total"><span>Selected type · all NYC</span><strong class="at-city-count"></strong><span>forecast requests</span></div></div>
      <div class="at-layout">
        <div class="at-map-column">
          <div class="at-map-stage">
            <svg class="at-map" role="group" aria-label="Forecast requests by borough"><title>New York City forecast</title><desc>Circles show totals for whole boroughs, not individual request locations. The Location selector provides the same borough selection.</desc><g class="at-map-layer"></g><g class="at-circles"></g><g class="at-leaders"></g></svg>
            <div class="at-labels"></div><div class="at-zoom-label"></div><div class="at-north" aria-hidden="true">↑<br>N</div>
            <div class="at-minimap" hidden><svg viewBox="60 0 680 640" role="img" aria-label="Selected borough within NYC"></svg><button type="button">← City overview</button></div>
          </div>
          <div class="at-map-legend"><span>Circle area = forecast requests</span><span>Borough totals, not street locations</span><span class="at-observed-legend" hidden>Borough labels and category rows show observed counts only after acceptance for model evaluation.</span></div>
        </div>
        <div class="at-summary"><h3 class="at-place"></h3><p class="at-measure-name"></p><div class="at-total"></div><p class="at-total-unit">forecast requests</p><p class="at-observed-total" hidden><span>Observed · checked</span><b></b></p><p class="at-share"></p></div>
        <div class="at-mix"><div class="at-mix-header"><h3>What makes up the forecast</h3><button type="button" class="at-all" hidden>All categories</button></div><div class="at-categories"></div><p class="at-category-note"></p><p class="at-other-note"></p></div>
      </div>
      <div class="at-comparison"><span class="at-reference-label"></span><strong class="at-reference-value"></strong><span class="at-reference-note"></span></div>
    </section>
    <button type="button" class="at-unknown"></button><p class="at-issued"></p>
    <p class="at-source">Boundaries: <a href="https://data.cityofnewyork.us/City-Government/Borough-Boundaries/gthc-hcne" target="_blank" rel="noopener noreferrer">NYC DCP · 26c</a></p>`;
  const $ = selector => root.querySelector(selector);
  const map = $('.at-map'), stage = $('.at-map-stage'), layer = $('.at-map-layer');
  const nodes = new Map(), categoryNodes = new Map();
  let current = null, transform = null, animation = 0;

  for (const feature of features) {
    const link = svgNode('a', { href: '#', 'aria-label': `Select ${feature.name}` });
    const outline = svgNode('path', { d: feature.path, class: 'at-outline' });
    link.append(outline);layer.append(link);
    link.addEventListener('click', event => { event.preventDefault();onBorough(feature.key); });
    const circle = svgNode('circle', { class: 'at-bubble' });$('.at-circles').append(circle);
    const leader = svgNode('line', { class: 'at-connector' });$('.at-leaders').append(leader);
    const label = document.createElement('button');label.type = 'button';label.className = 'at-map-label';
    label.innerHTML = '<span class="at-map-name"></span><div class="at-map-prediction"><small hidden>Forecast</small><strong></strong></div><span class="at-map-observed" hidden><small>Observed</small><b></b></span>';label.onclick = () => onBorough(feature.key);$('.at-labels').append(label);
    const mini = svgNode('path', { d: feature.path, class: 'at-mini-path' });$('.at-minimap svg').append(mini);
    nodes.set(feature.key, { link, outline, circle, leader, label, mini });
  }
  for (const [key, name] of Object.entries(boroughNames)) {
    const option = document.createElement('option');option.value = key;option.textContent = key ? name : 'All New York City';
    $('.at-location-select').append(option);
  }
  for (const category of categories) {
    const option = document.createElement('option');option.value = category.key;option.textContent = category.name;
    $('.at-type-select').append(option);
    const button = document.createElement('button');button.type = 'button';button.className = 'at-category';button.dataset.category = category.key;
    button.style.setProperty('--cat-color', `var(--at-${category.color})`);
    button.innerHTML = '<span class="at-cat-line"><span class="at-cat-name"></span><span class="at-cat-counts"><span class="at-cat-value"></span><small class="at-cat-observed" hidden></small></span></span><span class="at-track" aria-hidden="true"><span class="at-fill"></span></span>';
    button.querySelector('.at-cat-name').append(categoryLabel(category.key));
    button.onclick = () => onCategory(current?.category === category.key ? '' : category.key);
    $('.at-categories').append(button);categoryNodes.set(category.key, button);
  }
  $('.at-type-select').onchange = event => onCategory(event.target.value);
  $('.at-location-select').onchange = event => onBorough(event.target.value);
  $('.at-all').onclick = () => onCategory('');
  $('.at-back').onclick = $('.at-minimap button').onclick = () => onBorough('');
  $('.at-unknown').onclick = () => onBorough('UNKNOWN');

  function draw(position, width, height) {
    layer.setAttribute('transform', `translate(${position.x} ${position.y}) scale(${position.k})`);
    const values = features.map(feature => measure(current.run, feature.key, current.category));
    const maximum = Math.max(0, ...values.filter(value => value != null));
    const maxRadius = Math.min(width * .092, 42);
    const offsets = { BRONX: [.12, -.055], MANHATTAN: [-.17, -.015], QUEENS: [.13, .01], BROOKLYN: [.02, .115], 'STATEN ISLAND': [-.04, .09] };
    features.forEach((feature, index) => {
      const { circle, leader, label } = nodes.get(feature.key);
      const visible = !position.zoom || feature.key === current.borough;
      const x = feature.center[0] * position.k + position.x, y = feature.center[1] * position.k + position.y;
      circle.setAttribute('cx', x);circle.setAttribute('cy', y);
      circle.setAttribute('r', maximum && values[index] != null ? maxRadius * Math.sqrt(values[index] / maximum) : 0);
      circle.style.display = visible ? '' : 'none';
      const offset = position.zoom ? [0, 0] : offsets[feature.key];
      label.hidden = !visible;
      const positions = { BRONX: [.8, .24], MANHATTAN: [.2, .28], QUEENS: [.8, .47], BROOKLYN: [.57, .69], 'STATEN ISLAND': [.2, .94] };
      const anchor = root.classList.contains('has-observed') && !position.zoom ? positions[feature.key] : null;
      const halfWidth = label.offsetWidth / 2 + 5, halfHeight = label.offsetHeight / 2 + 5;
      const labelX = Math.max(halfWidth, Math.min(width - halfWidth, anchor ? anchor[0] * width : x + offset[0] * width));
      const labelY = Math.max(48, halfHeight, Math.min(height - halfHeight, anchor ? anchor[1] * height : y + offset[1] * height));
      label.style.left = `${labelX}px`;label.style.top = `${labelY}px`;label.hidden = !visible;
      for (const [key, value] of Object.entries({ x1: x, y1: y, x2: labelX, y2: labelY })) leader.setAttribute(key, value);
      leader.style.display = visible && !position.zoom ? '' : 'none';
    });
  }

  function renderMap(animate = false) {
    if (!current || root.hidden || !stage.clientWidth) return;
    const width = stage.clientWidth, height = stage.clientHeight;
    map.setAttribute('viewBox', `0 0 ${width} ${height}`);
    const selected = features.find(feature => feature.key === current.borough);
    const zoom = Boolean(selected && !current.category);
    for (const feature of features) {
      const link = nodes.get(feature.key).link;
      if (zoom && feature.key !== current.borough) {
        link.removeAttribute('href');link.setAttribute('aria-hidden', 'true');
      } else {
        link.setAttribute('href', '#');link.removeAttribute('aria-hidden');
      }
    }
    const bounds = zoom ? selected.bounds : [[85, 10], [715, 630]], padding = zoom ? 45 : 28;
    const scale = Math.min((width - 2 * padding) / (bounds[1][0] - bounds[0][0]), (height - 2 * padding - (zoom ? 32 : 0)) / (bounds[1][1] - bounds[0][1]));
    const target = { k: scale, x: (width - scale * (bounds[0][0] + bounds[1][0])) / 2,
      y: (height - scale * (bounds[0][1] + bounds[1][1])) / 2 - (zoom ? 10 : 0), zoom };
    cancelAnimationFrame(animation);
    const start = transform || target, started = performance.now();
    const motion = animate && !matchMedia('(prefers-reduced-motion: reduce)').matches;
    function frame(now) {
      const progress = motion ? Math.min(1, (now - started) / 500) : 1, eased = 1 - (1 - progress) ** 3;
      transform = { x: start.x + (target.x - start.x) * eased, y: start.y + (target.y - start.y) * eased,
        k: start.k + (target.k - start.k) * eased, zoom };
      draw(transform, width, height);
      if (progress < 1) animation = requestAnimationFrame(frame);
    }
    animation = requestAnimationFrame(frame);
    $('.at-minimap').hidden = !zoom;
    $('.at-zoom-label').textContent = zoom ? `${boroughNames[current.borough]} · geographic focus`
      : current.category ? 'Category across the city' : 'New York City · five boroughs';
  }
  new ResizeObserver(() => renderMap()).observe(stage);

  return { resize: () => renderMap(), update(options) {
    const animate = current && (current.borough !== options.borough || current.category !== options.category);
    current = options;
    const { run, borough, category, dateLabel, issuedLabel, referenceLabel, referenceValue, comparisonNote, dateContext,
      heading, rangeText, rangeNote, mode = 'tomorrow' } = options;
    const observed = (place, type = category) => mode !== 'tomorrow' ? measure(run, place, type, 'observed_count') : null;
    const zoomed = !category && features.some(feature => feature.key === borough);
    const visibleFeatures = zoomed ? features.filter(feature => feature.key === borough) : features;
    const hasObserved = visibleFeatures.some(feature => observed(feature.key) != null);
    const hasCategoryObserved = categories.some(item => observed(borough, item.key) != null);
    root.classList.toggle('has-observed', hasObserved);
    $('.at-observed-legend').hidden = !(hasObserved || hasCategoryObserved || observed('UNKNOWN') != null);
    $('.at-date').hidden = mode === 'history';
    root.classList.toggle('is-previous', mode === 'previous');
    $('.at-date > span').textContent = heading;
    $('.at-date-context').textContent = mode === 'previous' ? dateContext : 'Expected NYC 311 service requests, one day ahead.';
    $('.at-mapbar h3').textContent = mode !== 'tomorrow' ? hasObserved ? 'Forecast & observed by borough' : 'Forecast by borough' : 'Where to expect requests';
    $('.at-mix-header h3').textContent = hasCategoryObserved ? 'Forecast & observed by category' : 'What makes up the forecast';
    const selectedCategory = categories.find(item => item.key === category), name = selectedCategory?.name || 'All requests';
    const total = measure(run, borough, category), city = measure(run, '', category), scope = measure(run, borough);
    $('.at-headline-count').textContent = number(total);
    $('.at-headline-unit').textContent = `${name.toLowerCase()} forecast · ${boroughNames[borough]}`;
    $('.at-headline-range').textContent = rangeText;
    $('.at-range-note').textContent = rangeNote;
    const available = categoriesForRun(run).map(c => c.key);
    for (const option of $('.at-type-select').options) {
      option.hidden = !!option.value && !available.includes(option.value) && option.value !== category;
      option.disabled = !!option.value && !available.includes(option.value) && option.value !== category;
    }
    root.style.setProperty('--at-measure', selectedCategory ? `var(--at-${selectedCategory.color})` : 'var(--at-blue)');
    $('.at-date-label').textContent = dateLabel;$('.at-date-label').dateTime = run.target_date;
    $('.at-issued').textContent = issuedLabel;
    $('.at-type-select').value = category;$('.at-city-count').textContent = number(city);
    $('.at-location-select').value = borough;
    $('.at-type-icon').replaceChildren(categoryIcon(category));
    $('.at-place').textContent = boroughNames[borough];$('.at-measure-name').textContent = name;$('.at-total').textContent = number(total);
    $('.at-observed-total').hidden = observed(borough) == null;
    $('.at-observed-total b').textContent = number(observed(borough));
    $('.at-active-filter').textContent = selectedCategory ? `${name} · compare across NYC` : 'All categories';
    $('.at-all').hidden = !category;$('.at-back').hidden = !borough;
    if (city == null || total == null) $('.at-share').textContent = 'Complete forecast counts are unavailable for this selection.';
    else if (!city) $('.at-share').textContent = 'No requests forecast in this category.';
    else if (borough) $('.at-share').textContent = `${percent(total / city)} of NYC’s ${number(city)} forecast requests${category ? ' in this category' : ''}`;
    else {
      const ranked = features.map(feature => ({ name: feature.name, value: measure(run, feature.key, category) })).sort((a, b) => b.value - a.value);
      const leaders = ranked.filter(item => item.value === ranked[0].value);
      $('.at-share').textContent = !ranked[0].value ? `All ${number(city)} requests have an unknown borough.`
        : leaders.length > 1 ? `${leaders.length} boroughs share the highest count · ${number(ranked[0].value)} each`
          : `${ranked[0].name} leads · ${number(ranked[0].value)} requests (${percent(ranked[0].value / city)})`;
    }
    for (const item of categories) {
      const button = categoryNodes.get(item.key), value = measure(run, borough, item.key), active = category === item.key;
      button.hidden = !available.includes(item.key);
      button.querySelector('.at-cat-value').textContent = number(value);
      const checked = observed(borough, item.key), observedNode = button.querySelector('.at-cat-observed');
      observedNode.hidden = checked == null;observedNode.textContent = checked == null ? '' : `Observed ${number(checked)}`;
      button.querySelector('.at-fill').style.width = `${scope && value != null ? value / scope * 100 : 0}%`;
      button.classList.toggle('is-active', active);button.setAttribute('aria-pressed', String(active));
      button.setAttribute('aria-label', `${item.name}: ${number(value)} forecast requests.${checked == null ? '' : ` ${number(checked)} checked observed requests.`} Select category.`);
    }
    for (const feature of features) {
      const { outline, label, mini } = nodes.get(feature.key), active = feature.key === borough, value = measure(run, feature.key, category);
      outline.classList.toggle('is-active', active);mini.classList.toggle('is-active', active);label.classList.toggle('is-active', active);
      label.querySelector('span').textContent = feature.name;label.querySelector('strong').textContent = number(value);
      const checked = observed(feature.key), observedNode = label.querySelector('.at-map-observed');
      observedNode.hidden = checked == null;observedNode.querySelector('b').textContent = number(checked);
      label.querySelector('.at-map-prediction small').hidden = checked == null;
      label.setAttribute('aria-label', `Select ${feature.name}, ${value == null ? 'unavailable' : number(value)} forecast ${name.toLowerCase()}${checked == null ? '' : `, ${number(checked)} checked observed requests`}`);
    }
    $('.at-category-note').textContent = category && !available.includes(category)
      ? 'Heat / hot water was included in Other requests for this publication; no separate forecast is available.'
      : selectedCategory && total != null && scope
      ? `${name}: ${percent(total / scope)} of ${boroughNames[borough]}'s forecast.` : 'Select a category to compare boroughs on the map.';
    const unknown = measure(run, 'UNKNOWN', category);
    const other = measure(run, borough, 'OTHER');
    $('.at-other-note').textContent = `${scope && other != null ? `Other requests: ${percent(other / scope)} of this location’s forecast. ` : ''}${available.includes('HEAT/HOT WATER') ? 'Heat and hot water are shown separately; Other combines the remaining request types.' : 'This publication includes heat and hot water in Other requests.'}`;
    $('.at-unknown').textContent = unknown == null ? 'Unknown-borough counts unavailable · outside the map'
      : `${number(unknown)} forecast requests without a borough · outside the map`;
    if (observed('UNKNOWN') != null) $('.at-unknown').textContent += ` · Observed ${number(observed('UNKNOWN'))} (checked)`;
    $('.at-reference-label').textContent = referenceLabel;
    $('.at-reference-value').textContent = number(referenceValue);
    $('.at-reference-note').textContent = comparisonNote;
    map.setAttribute('aria-label', `${name} forecast${hasObserved ? ' and checked observed counts' : ''} for ${dateLabel}, five NYC boroughs. ${boroughNames[borough]} selected.`);
    renderMap(animate);
  } };
}
