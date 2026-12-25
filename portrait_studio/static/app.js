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
  // 1.3: Export, Verwaltung und Einstellungs-Bereiche
  export: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3',
  import: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12',
  aiversions: 'M12 3l1.9 5.6L19.5 10l-5.6 1.9L12 17.5l-1.9-5.6L4.5 10l5.6-1.4zM19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z',
  mail: 'M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM22 6l-10 7L2 6',
  clock: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 6v6l4 2',
  shield: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10zM9 12l2 2 4-4',
  printer: 'M6 9V2h12v7M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2M6 14h12v8H6z',
  layers: 'M12 2l10 5-10 5L2 7zM2 17l10 5 10-5M2 12l10 5 10-5',
  plug: 'M12 22v-5M9 8V2M15 8V2M18 8v5a6 6 0 0 1-12 0V8z',
  // Aktions-Symbole (Verzeichnis)
  chat: 'M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z',
  trash: 'M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6M10 11v6M14 11v6',
  edit: 'M12 20h9M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z',
  check: 'M20 6L9 17l-5-5',
};
// Einheitlicher Symbol-Knopf (1.3): Farbe = Art der Aktion (blue aufnehmen, green senden, red löschen, gray bearbeiten)
function iconBtn(name, color, title, onclick, href) {
  const b = el(href ? 'a' : 'button', { className: `ibtn ${color}`, title, ariaLabel: title, ...(href ? { href } : { type: 'button', onclick }) });
  b.append(icon(name));
  return b;
}
// Einstellungen (1.3): ein Menüpunkt je Bereich, alle auf settings.html?s=<bereich> (siehe settings.html SECTIONS)
const SETTINGS_NAV = [['allgemein', 'Allgemein', 'settings'], ['ki', 'KI & Verbrauch', 'aiversions'],
  ['mail', 'E-Mail & Nachrichten', 'mail'], ['ablauf', 'Erinnerungen & Abläufe', 'clock'], ['pruefung', 'Fotoprüfung', 'shield'],
  ['ausgabe', 'Ausgabe & Druck', 'printer'], ['hintergruende', 'Hintergründe', 'layers'], ['anbindungen', 'Anbindungen & API', 'plug']];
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
    ['/', 'Aufnehmen', 'index.html'], ['/invites.html', 'Einladungen', 'invites.html'], ['/gallery.html', 'Galerie', 'gallery.html'],
    ['/export.html', 'Export', 'export.html']];
  // Verwaltung (nur Admin): Benutzer, Bestandsfotos, KI-Versionen, Protokoll; darunter die Einstellungs-Bereiche
  const admin = me.role === 'admin' ? [['/admin.html', 'Benutzer', 'admin.html'], ['/import.html', 'Bestandsfotos', 'import.html'],
    ['/aiversions.html', 'KI-Versionen', 'aiversions.html'], ['/audit.html', 'Protokoll', 'audit.html']] : [];
  const conf = me.role === 'admin' ? SETTINGS_NAV.map(([s, label, ic]) => [`/settings.html?s=${s}`, label, `settings.html?s=${s}`, ic]) : [];
  // SP-42: Betrachter:innen sehen keine Aufnahme-/Einladungsseiten; Seiten blenden Bearbeiten-Knöpfe aus (.edit-only)
  // Achtung: neue Liste bauen, nicht die alte leeren – sonst verschwindet bei Admins das ganze Menü (Fehler SP-42)
  const visible = me.role === 'viewer' ? work.filter(([, , page]) => !['index.html', 'invites.html'].includes(page)) : work;
  if (me.role === 'viewer') document.documentElement.classList.add('viewer');
  const item = ([href, label, page, ic]) => {
    const key = page.split('.')[0] + (page.includes('?s=') ? '-' + page.split('?s=')[1] : '');
    return el('a', { href, className: 'item' + (page === active ? ' on' : ''), id: 'nav-' + key,
      ariaCurrent: page === active ? 'page' : null }, icon(ic || key), el('span', { textContent: label }));
  };
  const logout = el('a', { href: '#', title: 'Abmelden', ariaLabel: 'Abmelden', onclick: async (e) => {
    e.preventDefault(); await fetch('/api/logout', { method: 'POST' }); location.href = '/login.html'; } }, icon('logout'));
  const name = me.display_name || me.username;
  const initials = name.split(/[\s._-]+/).filter(Boolean).slice(0, 2).map(w => w[0]).join('') || '?';
  const side = el('nav', { className: 'side', ariaLabel: 'Hauptnavigation' },
    el('a', { className: 'brand', href: '/dashboard.html' }, el('img', { src: '/brand/mark-coral.svg', alt: '', width: 26, height: 32 }), 'Portrait Studio'),
    el('div', { className: 'sec', textContent: 'Arbeitsbereich' }), ...visible.map(item),
    admin.length ? el('div', { className: 'sec', textContent: 'Verwaltung' }) : null, ...admin.map(item),
    conf.length ? el('div', { className: 'sec', textContent: 'Einstellungen' }) : null, ...conf.map(item),
    el('div', { className: 'grow' }),
    // SP-100 AGPL §13: Quellcode-Angebot für alle, die die App über das Netzwerk benutzen
    el('a', { className: 'src', href: '/source', target: '_blank', rel: 'noopener', textContent: 'Quellcode (AGPL-3.0)' }),
    el('div', { className: 'me' }, el('span', { className: 'avatar', textContent: initials }),
      el('div', { className: 'who' }, el('span', { textContent: name }), el('small', { textContent: (ROLE[me.role] || me.role) + (me.version ? ' · v' + me.version : '') })),
      el('a', { href: '/profile.html', title: 'Profil', ariaLabel: 'Profil', id: 'nav-profile', className: active === 'profile.html' ? 'on' : '' }, icon('profile')),
      logout));
  const current = [...work, ...admin, ...conf, ['/profile.html', 'Profil', 'profile.html']].find(([, , page]) => page === active);
  const head = el('header', { className: 'mobile' },
    el('button', { type: 'button', ariaLabel: 'Menü öffnen', onclick: () => document.body.classList.toggle('menu-open') }, icon('menu')),
    el('b', {}, el('img', { src: '/brand/mark-coral.svg', alt: '', width: 18, height: 22 }), 'Portrait Studio'), el('span', { className: 'title', textContent: current ? current[1] : '' }));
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
  downloadPost.last = r.headers;  // SP-79: weitere Zähler (z. B. x-exported-avatars) für die Meldung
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
