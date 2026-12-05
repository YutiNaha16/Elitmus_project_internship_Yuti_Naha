/* Covalent front-end behaviours. Progressive enhancement: every form works without JS. */
(function () {
  const root = document.documentElement;
  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || '';

  /* Theme toggle */
  document.addEventListener('click', function (e) {
    const t = e.target.closest('[data-theme-toggle]');
    if (!t) return;
    const isDark = root.getAttribute('data-theme') === 'dark' ||
      (!root.getAttribute('data-theme') && matchMedia('(prefers-color-scheme: dark)').matches);
    const next = isDark ? 'light' : 'dark';
    root.setAttribute('data-theme', next);
    try { localStorage.setItem('covalent-theme', next); } catch (err) {}
  });

  /* Bottom sheets */
  let lastFocus = null;
  function openSheet(id) {
    const s = document.getElementById(id), scrim = document.getElementById(id + '-scrim');
    if (!s) return;
    lastFocus = document.activeElement; s.hidden = false; if (scrim) scrim.hidden = false;
    const f = s.querySelector('textarea, input:not([type=hidden]), button'); if (f) f.focus();
  }
  function closeSheet(s) {
    s.hidden = true; const scrim = document.getElementById(s.id + '-scrim'); if (scrim) scrim.hidden = true;
    if (lastFocus) lastFocus.focus();
  }
  document.addEventListener('click', function (e) {
    const o = e.target.closest('[data-open-sheet]');
    if (o) { e.preventDefault(); openSheet(o.dataset.openSheet); return; }
    const c = e.target.closest('[data-close-sheet]');
    if (c) { e.preventDefault(); closeSheet(c.closest('.sheet')); return; }
    if (e.target.classList.contains('scrim')) { const s = document.getElementById(e.target.id.replace('-scrim', '')); if (s) closeSheet(s); }
  });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') document.querySelectorAll('.sheet:not([hidden])').forEach(closeSheet); });

  /* Character counters */
  document.querySelectorAll('[data-count]').forEach(function (el) {
    const out = document.getElementById(el.dataset.count);
    const upd = () => { if (out) out.textContent = (el.maxLength - el.value.length) + ' characters left'; };
    el.addEventListener('input', upd); upd();
  });

  /* Countdown */
  document.querySelectorAll('[data-countdown]').forEach(function (el) {
    let s = parseInt(el.dataset.countdown, 10);
    const fmt = n => String(Math.floor(n / 60)).padStart(2, '0') + ':' + String(n % 60).padStart(2, '0');
    el.textContent = fmt(s);
    setInterval(function () { if (s > 0) { s--; el.textContent = fmt(s); } }, 1000);
  });

  /* Auto-dismiss toasts */
  setTimeout(function () { document.querySelectorAll('.toast').forEach(t => t.remove()); }, 6000);

  /* Confirm destructive actions */
  document.addEventListener('submit', function (e) {
    const msg = e.target.getAttribute('data-confirm');
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  /* City -> area select */
  const city = document.getElementById('city'), area = document.getElementById('area');
  if (city && area) {
    const filter = () => { Array.from(area.options).forEach(o => { if (o.value) o.hidden = o.dataset.city !== city.value; });
      if (area.selectedOptions[0] && area.selectedOptions[0].hidden) area.value = ''; };
    city.addEventListener('change', filter); filter();
  }

  /* Chat: send without reload + poll every 3 s (Vercel has no WebSockets) */
  const thread = document.querySelector('[data-thread]');
  if (thread) {
    const base = thread.dataset.thread;
    let last = parseInt(thread.dataset.last || '0', 10);
    const form = document.getElementById('composer');
    function render(m) {
      if (document.querySelector('[data-mid="' + m.id + '"]')) return;
      const d = document.createElement('div');
      d.className = 'msg ' + (m.mine ? 'me' : 'them'); d.dataset.mid = m.id; d.textContent = m.body;   // textContent: no XSS
      thread.appendChild(d);
      if (m.nudge) {
        const n = document.getElementById('live-nudge');
        if (n) { n.hidden = false; n.querySelector('b').textContent = m.nudge; }
      }
      last = Math.max(last, m.id);
      d.scrollIntoView({ block: 'end' });
    }
    async function poll() {
      if (document.hidden) return;
      try {
        const r = await fetch(base + '?after=' + last, { headers: { 'Accept': 'application/json' }, credentials: 'same-origin' });
        if (r.ok) { const j = await r.json(); j.messages.forEach(render); }
      } catch (e) {}
    }
    setInterval(poll, 3000);
    if (form) form.addEventListener('submit', async function (e) {
      e.preventDefault();
      const input = form.querySelector('[name=body]');
      if (!input.value.trim()) return;
      const body = new FormData(form);
      try {
        const r = await fetch(form.action, { method: 'POST', body, headers: { 'Accept': 'application/json', 'X-CSRF-Token': csrf }, credentials: 'same-origin' });
        const j = await r.json();
        if (r.ok) { render(j.message); input.value = ''; const hint = document.getElementById('send-error'); if (hint) hint.textContent = ''; }
        else { const hint = document.getElementById('send-error'); if (hint) hint.textContent = j.error || 'Message not sent.'; }
      } catch (err) { form.submit(); }
    });
    const end = thread.lastElementChild; if (end) end.scrollIntoView({ block: 'end' });
  }

  /* Register the service worker (installable PWA) */
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(function () {});
})();
