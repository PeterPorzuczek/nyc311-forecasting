const asDate = value => new Date(`${value}T12:00:00Z`);
const isoDate = value => value.toISOString().slice(0, 10);

export function shiftMonth(month, delta) {
  const date = asDate(`${month}-01`);
  date.setUTCMonth(date.getUTCMonth() + delta);
  return isoDate(date).slice(0, 7);
}

export function monthGrid(month) {
  const first = asDate(`${month}-01`), next = asDate(`${shiftMonth(month, 1)}-01`);
  const count = Math.round((next - first) / 86400000), offset = (first.getUTCDay() + 6) % 7;
  return Array.from({ length: Math.ceil((offset + count) / 7) * 7 }, (_, i) =>
    i < offset || i >= offset + count ? null : `${month}-${String(i - offset + 1).padStart(2, '0')}`);
}

const label = date => new Intl.DateTimeFormat('en-US', {
  weekday: 'long', month: 'long', day: 'numeric', year: 'numeric', timeZone: 'UTC',
}).format(asDate(date));

export function mountCalendar(root, { onSelect }) {
  root.innerHTML = `<button type="button" class="outlook-date" aria-label="Historical forecast date" aria-haspopup="dialog" aria-expanded="false" popovertarget="history-calendar"></button>
    <div id="history-calendar" class="outlook-calendar" popover role="dialog" aria-label="Choose forecast date" aria-describedby="history-calendar-legend">
      <div class="outlook-calendar-heading"><strong>Choose forecast date</strong><button type="button" class="outlook-calendar-close" aria-label="Close calendar">×</button></div>
      <div class="outlook-calendar-nav"><button type="button" class="outlook-month-prev" aria-label="Previous month">←</button><h3 class="outlook-calendar-month" id="history-calendar-month" aria-live="polite"></h3><button type="button" class="outlook-month-next" aria-label="Next month">→</button></div>
      <button type="button" class="outlook-calendar-tomorrow" hidden></button>
      <div class="outlook-calendar-weekdays" aria-hidden="true">${['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(day => `<span>${day}</span>`).join('')}</div>
      <div class="outlook-calendar-days" role="group" aria-labelledby="history-calendar-month"></div>
      <p id="history-calendar-legend" class="outlook-calendar-legend"><span aria-hidden="true"></span>Orange days have a forecast</p>
    </div>`;
  const $ = selector => root.querySelector(selector);
  const trigger = $('.outlook-date'), popup = $('.outlook-calendar'), days = $('.outlook-calendar-days');
  let available = new Set(), selected = null, month = null, tomorrow = null;
  let refreshing = false, resumeFocus = null;
  const isOpen = () => popup.matches(':popover-open');
  function close(restoreFocus = false) {
    refreshing = false;resumeFocus = null;popup.removeAttribute('aria-busy');
    if (isOpen()) popup.hidePopover();
    trigger.setAttribute('aria-expanded', 'false');
    if (restoreFocus) trigger.focus({ preventScroll: true });
  }
  function focusDay(date) {
    const buttons = [...days.querySelectorAll('button:not(:disabled)')];
    const target = buttons.find(button => button.dataset.date === date) || buttons[0];
    buttons.forEach(button => button.tabIndex = button === target ? 0 : -1);
    (target || $('.outlook-month-prev')).focus({ preventScroll: true });
  }
  function render() {
    if (!month) return;
    $('.outlook-calendar-month').textContent = new Intl.DateTimeFormat('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(asDate(`${month}-01`));
    const tabDate = available.has(selected) && selected.startsWith(month) ? selected : [...available].sort().find(date => date.startsWith(month));
    days.replaceChildren(...monthGrid(month).map(date => {
      const node = document.createElement(date ? 'button' : 'span');
      if (!date) { node.setAttribute('aria-hidden', 'true');return node; }
      node.type = 'button';node.className = 'outlook-calendar-day';node.dataset.date = date;
      node.textContent = String(Number(date.slice(-2)));node.disabled = !available.has(date);
      node.tabIndex = date === tabDate ? 0 : -1;
      node.setAttribute('aria-label', `${date === tomorrow ? 'Tomorrow · ' : ''}${label(date)} · ${node.disabled ? 'No forecast' : 'Forecast available'}`);
      node.setAttribute('aria-pressed', String(date === selected));
      node.onclick = () => { close(true);onSelect(date); };
      return node;
    }));
  }
  function moveMonth(delta, focus = false) {
    month = shiftMonth(month, delta);render();
    if (focus) focusDay(selected);
  }
  $('.outlook-month-prev').onclick = () => moveMonth(-1);
  $('.outlook-month-next').onclick = () => moveMonth(1);
  $('.outlook-calendar-close').onclick = () => close(true);
  $('.outlook-calendar-tomorrow').onclick = () => { close(true);onSelect(tomorrow); };
  popup.addEventListener('beforetoggle', event => {
    const opening = event.newState === 'open';
    trigger.setAttribute('aria-expanded', String(opening));
    if (opening) {
      month = (selected || [...available].sort().at(-1)).slice(0, 7);render();
      requestAnimationFrame(() => { if (isOpen()) focusDay(selected); });
    } else { refreshing = false;resumeFocus = null;popup.removeAttribute('aria-busy'); }
  });
  popup.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.preventDefault();close(true);return; }
    const current = event.target.dataset.date;
    if (!current) return;
    if (['PageUp', 'PageDown'].includes(event.key)) {
      event.preventDefault();moveMonth((event.key === 'PageUp' ? -1 : 1) * (event.shiftKey ? 12 : 1), true);return;
    }
    const offsets = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
    if (event.key === 'Home' || event.key === 'End') {
      event.preventDefault();
      const dates = [...available].filter(date => date.startsWith(month)).sort();
      focusDay(event.key === 'Home' ? dates[0] : dates.at(-1));return;
    }
    if (!Object.hasOwn(offsets, event.key)) return;
    event.preventDefault();
    const offset = offsets[event.key], next = asDate(current);next.setUTCDate(next.getUTCDate() + offset);
    const sorted = [...available].sort(), target = isoDate(next);
    const date = offset > 0 ? sorted.find(day => day >= target) : sorted.reverse().find(day => day <= target);
    if (date) { month = date.slice(0, 7);render();focusDay(date); }
  });
  return {
    update({ dates, selectedDate, tomorrow: nextTomorrow }) {
      if (refreshing) return;
      const restore = resumeFocus;resumeFocus = null;
      const changed = restore || tomorrow !== nextTomorrow || selected !== selectedDate || dates.length !== available.size || dates.some(date => !available.has(date));
      const focusedDate = days.contains(document.activeElement) ? document.activeElement.dataset.date : null;
      popup.removeAttribute('aria-busy');
      $('.outlook-month-prev').disabled = false;$('.outlook-month-next').disabled = false;
      available = new Set(dates);
      tomorrow = nextTomorrow;
      const shortcut = $('.outlook-calendar-tomorrow');
      shortcut.hidden = !tomorrow;shortcut.disabled = !available.has(tomorrow);
      shortcut.textContent = tomorrow ? `Tomorrow · ${new Intl.DateTimeFormat('en-US', {month:'short',day:'numeric',timeZone:'UTC'}).format(asDate(tomorrow))}${shortcut.disabled ? ' · Not published' : ''}` : '';
      shortcut.setAttribute('aria-label', tomorrow ? `Tomorrow, ${label(tomorrow)}${shortcut.disabled ? ', not published' : ''}` : 'Tomorrow');
      if (selected !== selectedDate) month = selectedDate?.slice(0, 7) || null;
      selected = selectedDate;
      trigger.disabled = !dates.length;
      trigger.textContent = selected ? `${label(selected)} ▾` : 'No forecast dates';
      trigger.setAttribute('aria-label', selected ? `Historical forecast date: ${label(selected)}` : 'Historical forecast date: No forecast dates');
      trigger.dataset.date = selected || '';
      if (!dates.length) close();
      else if (isOpen() && changed) {
        render();
        if (restore?.date || focusedDate) focusDay(restore?.date || focusedDate);
        else if (restore?.element && popup.contains(restore.element)) restore.element.focus({preventScroll:true});
      }
    },
    close: () => close(),
    suspend() {
      if (!isOpen() || refreshing) return;
      refreshing = true;
      resumeFocus = {date:document.activeElement.dataset.date,element:document.activeElement};
      popup.setAttribute('aria-busy','true');
      root.querySelectorAll('button:not(.outlook-calendar-close)').forEach(button => button.disabled = true);
      $('.outlook-calendar-close').focus({preventScroll:true});
    },
    resume: () => { refreshing = false; },
    cancelPending() {
      const wasOpen = isOpen();refreshing = false;resumeFocus = null;return wasOpen;
    },
  };
}
