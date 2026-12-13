// SP-23: Gemeinsame Helfer aller angemeldeten Seiten: API-Aufrufe, DOM-Bau, Navigation.
// Texte immer per textContent (el) einsetzen – Namen kommen von Nutzer:innen (kein XSS).
const $ = (s, root = document) => root.querySelector(s);
const el = (tag, props = {}, ...kids) => {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids.filter(k => k !== null && k !== undefined && k !== false));
  return e;
};
const GROUP = { mitarbeitende: 'Mitarbeitende', bewohnende: 'Bewohnende' };
const fmtDate = (t, withTime = true) => t ? new Date(t * 1000)[withTime ? 'toLocaleString' : 'toLocaleDateString']('de-CH') : '–';

// Session abgelaufen -> Login
async function authFetch(url, opts) {
  const r = await fetch(url, { cache: 'no-store', ...opts });  // nie alte API-Antworten aus dem Browser-Cache
  if (r.status === 401) { location.href = '/login.html'; throw new Error('Bitte erneut anmelden.'); }
  return r;
}
// JSON-API: wirft Error mit Server-Meldung
async function api(url, opts = {}) {
  if (opts.json !== undefined) {
    opts = { ...opts, body: JSON.stringify(opts.json), headers: { 'Content-Type': 'application/json' } };
    delete opts.json;
  }
  const r = await authFetch(url, opts);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : r.statusText);
  return j;
}

const ME = api('/api/me');

// SP-63: Linienicons (eigene, 24er-Raster, stroke = currentColor) für die Seitennavigation
const ICON = {
  dashboard: 'M3 13h8V3H3zM13 21h8V11h-8zM3 21h8v-6H3zM13 3v6h8V3z',
  persons: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75',
  index: 'M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2zM12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
  invites: 'M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71',
  gallery: 'M3 3h18v18H3zM8.5 10a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM21 15l-5-5L5 21',
  admin: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21v-1a6 6 0 0 1 9-5.2M19 15v6M16 18h6',
  settings: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z',
  audit: 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h8M8 9h2',
  profile: 'M12 12a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM20 21a8 8 0 0 0-16 0',
  logout: 'M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9',
  menu: 'M3 6h18M3 12h18M3 18h18',
};
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('fill', 'none'); svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '1.8'); svg.setAttribute('stroke-linecap', 'round'); svg.setAttribute('stroke-linejoin', 'round');
  svg.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path'); path.setAttribute('d', ICON[name] || '');
  svg.append(path);
  return svg;
}
const ROLE = { admin: 'Administration', editor: 'Bearbeitung', viewer: 'Nur lesen' };

// Navigation (SP-63): feste Seitenleiste links, mobil per Menü-Knopf. active = Dateiname der aktuellen Seite.
// Reihenfolge folgt dem Ablauf (SP-62): Verzeichnis zuerst -> Aufnehmen/Einladen -> Galerie.
async function nav(active) {
  const me = await ME;
  const work = [['/dashboard.html', 'Übersicht', 'dashboard.html'], ['/persons.html', 'Verzeichnis', 'persons.html'],
    ['/', 'Aufnehmen', 'index.html'], ['/invites.html', 'Einladungen', 'invites.html'], ['/gallery.html', 'Galerie', 'gallery.html']];
  const admin = me.role === 'admin' ? [['/admin.html', 'Benutzer', 'admin.html'], ['/settings.html', 'Einstellungen', 'settings.html'],
    ['/audit.html', 'Protokoll', 'audit.html']] : [];
  // SP-42: Betrachter:innen sehen keine Aufnahme-/Einladungsseiten; Seiten blenden Bearbeiten-Knöpfe aus (.edit-only)
  // Achtung: neue Liste bauen, nicht die alte leeren – sonst verschwindet bei Admins das ganze Menü (Fehler SP-42)
  const visible = me.role === 'viewer' ? work.filter(([, , page]) => !['index.html', 'invites.html'].includes(page)) : work;
  if (me.role === 'viewer') document.documentElement.classList.add('viewer');
  const item = ([href, label, page]) => {
    const key = page.split('.')[0];
    return el('a', { href, className: 'item' + (page === active ? ' on' : ''), id: 'nav-' + key,
      ariaCurrent: page === active ? 'page' : null }, icon(key), el('span', { textContent: label }));
  };
  const logout = el('a', { href: '#', title: 'Abmelden', ariaLabel: 'Abmelden', onclick: async (e) => {
    e.preventDefault(); await fetch('/api/logout', { method: 'POST' }); location.href = '/login.html'; } }, icon('logout'));
  const name = me.display_name || me.username;
  const initials = name.split(/[\s._-]+/).filter(Boolean).slice(0, 2).map(w => w[0]).join('') || '?';
  const side = el('nav', { className: 'side', ariaLabel: 'Hauptnavigation' },
    el('a', { className: 'brand', href: '/dashboard.html' }, el('span', { className: 'logo', textContent: 'PS' }), 'Portrait-Studio'),
    el('div', { className: 'sec', textContent: 'Arbeitsbereich' }), ...visible.map(item),
    admin.length ? el('div', { className: 'sec', textContent: 'Verwaltung' }) : null, ...admin.map(item),
    el('div', { className: 'grow' }),
    el('div', { className: 'me' }, el('span', { className: 'avatar', textContent: initials }),
      el('div', { className: 'who' }, el('span', { textContent: name }), el('small', { textContent: (ROLE[me.role] || me.role) + (me.version ? ' · v' + me.version : '') })),
      el('a', { href: '/profile.html', title: 'Profil', ariaLabel: 'Profil', id: 'nav-profile', className: active === 'profile.html' ? 'on' : '' }, icon('profile')),
      logout));
  const current = [...work, ...admin, ['/profile.html', 'Profil', 'profile.html']].find(([, , page]) => page === active);
  const head = el('header', { className: 'mobile' },
    el('button', { type: 'button', ariaLabel: 'Menü öffnen', onclick: () => document.body.classList.toggle('menu-open') }, icon('menu')),
    el('b', { textContent: 'Portrait-Studio' }), el('span', { className: 'title', textContent: current ? current[1] : '' }));
  document.body.classList.add('has-side');
  document.body.prepend(head, side);
  // Klick auf den abgedunkelten Bereich schließt das mobile Menü
  document.addEventListener('click', (e) => {
    if (document.body.classList.contains('menu-open') && !side.contains(e.target) && !head.contains(e.target)) document.body.classList.remove('menu-open');
  });
  refreshPending();
  if (me.role === 'admin' && !me.totp_enabled) {  // SP-42c: Pflicht-Hinweis
    api('/api/me').then(m => {
      if (m.require_2fa && active !== 'profile.html') document.querySelector('main').prepend(el('div', { className: 'card', style: 'border-color:#fcd34d;background:#fffbeb' },
        el('span', { className: 'warn', textContent: '⚠ Für Admins ist die Zwei-Faktor-Anmeldung vorgeschrieben. ' }),
        el('a', { href: '/profile.html', textContent: 'Jetzt im Profil einrichten' })));
    }).catch(() => {});
  }
  return me;
}

// SP-38: Anzahl "zu prüfen" als Badge an "Galerie"
async function refreshPending() {
  try {
    const { pending } = await api('/api/portraits/pending-count');
    const a = $('#nav-gallery');
    if (!a) return;
    a.querySelector('.badge')?.remove();
    if (pending) a.append(' ', el('span', { className: 'badge pend', textContent: pending, title: 'zu prüfen' }));
  } catch { /* Navigation darf nicht scheitern */ }
}

// Meldung in einem Container anzeigen (ersetzt vorherige)
function say(box, cls, text) { box.replaceChildren(el('p', { className: cls, textContent: text })); }

// Zwischenablage (nur HTTPS/localhost) mit Fallback-Dialog
async function copyText(text, btn) {
  try { await navigator.clipboard.writeText(text); if (btn) btn.textContent = '✔ kopiert'; }
  catch { window.prompt('Kopieren:', text); }
}

// Datei per POST holen und speichern (Export). Gibt die Anzahl exportierter Bilder zurück; wirft bei Fehler.
async function downloadPost(url, fields) {
  const fd = new FormData();
  for (const [k, v] of Object.entries(fields)) fd.append(k, v);
  const r = await authFetch(url, { method: 'POST', body: fd });
  if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.detail || r.statusText); }
  const name = (/filename="([^"]+)"/.exec(r.headers.get('content-disposition') || '') || [])[1] || 'export';
  const blob = await r.blob();
  const a = el('a', { href: URL.createObjectURL(blob), download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  return Number(r.headers.get('x-exported-count') || 1);
}

// Hintergrund-Auswahl füllen (Standard vorausgewählt). Gibt die /api/presets-Antwort zurück.
async function fillBackgrounds(select, { withDefaultLabel = true } = {}) {
  const p = await api('/api/presets');
  select.replaceChildren(...Object.entries(p.presets).map(([k, label]) =>
    new Option(label + (withDefaultLabel && k === p.default ? ' (Standard)' : ''), k, k === p.default, k === p.default)));
  return p;
}
