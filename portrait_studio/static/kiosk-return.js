// SP-59: Kiosk – Rückkehr der Aufnahmeseite (/e?kiosk=1#<token>) zum Startbildschirm /kiosk.
// Nur aktiv mit ?kiosk=1, sonst ohne Wirkung (normale Einladungslinks bleiben unverändert).
//  - Knopf „Abbrechen“ oben: sofort zurück zum Start.
//  - Untätigkeit (IDLE_MS ohne Berührung/Taste): Hinweis mit Countdown, „Weiter“ hält die Seite offen; sonst zurück.
//    Während der Verarbeitung (#busy sichtbar) wird nicht gewarnt – dort wartet die Person ja.
//  - Endzustand (Foto übernommen, Verzicht oder ungültiger Link; invite.html ersetzt #intro): nach DONE_S zurück.
// location.replace: die Aufnahmeseite bleibt nicht im Verlauf – die nächste Person kommt nicht per „Zurück“ dorthin.
// Texte über i18n.js (psT), Elemente per createElement/textContent (kein innerHTML).
(function () {
  'use strict';
  if (new URLSearchParams(location.search).get('kiosk') !== '1') return;
  const IDLE_MS = 120000, WARN_S = 20, DONE_S = 10;
  const T = (k, de, v) => (window.psT ? window.psT(k, de, v) : de);
  const home = () => location.replace('/kiosk');

  function el(tag, css, text) {
    const e = document.createElement(tag);
    if (css) e.style.cssText = css;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  const btnCss = 'width:auto;margin:0;padding:12px 16px;min-height:44px;border-radius:10px;font-size:1rem;font-weight:600;cursor:pointer;';

  // Abbrechen-Knopf oben links (rechts liegt die Sprachwahl)
  const cancel = el('button', btnCss + 'position:fixed;top:10px;left:10px;z-index:20;background:#241f36;color:#FFF4E8;' +
                    'border:1px solid #3a3350;');
  cancel.type = 'button';
  cancel.id = 'kiosk-cancel';
  cancel.addEventListener('click', home);

  // Hinweis-Dialog bei Untätigkeit / nach dem Ende
  // Sichtbarkeit über style.display (das hidden-Attribut würde vom Inline-display überstimmt)
  const box = el('div', 'position:fixed;inset:0;z-index:30;background:rgba(10,8,18,.85);display:none;' +
                 'align-items:center;justify-content:center;padding:20px;');
  box.id = 'kiosk-box';
  box.setAttribute('role', 'alertdialog');
  box.setAttribute('aria-modal', 'true');
  const card = el('div', 'background:#241f36;color:#FFF4E8;border-radius:14px;padding:22px;max-width:420px;text-align:center;');
  const text = el('p', 'font-size:1.2rem;margin:0 0 16px;');
  text.id = 'kiosk-text';
  text.setAttribute('aria-live', 'assertive');
  const stay = el('button', btnCss + 'display:block;width:100%;margin:0;border:0;background:#FF5A36;color:#181425;');
  stay.type = 'button';
  const back = el('button', btnCss + 'display:block;width:100%;margin-top:10px;background:transparent;color:#b3aac6;' +
                  'border:1px solid #3a3350;');
  back.type = 'button';
  back.addEventListener('click', home);
  card.append(text, stay, back);
  box.append(card);

  let idle = null, tick = null, left = 0, mode = '';   // mode: '' | 'warn' | 'done'
  function label() {
    cancel.textContent = T('kio.cancel', '✕ Abbrechen');
    stay.textContent = T('kio.stay', 'Weiter aufnehmen');
    back.textContent = T('kio.back', 'Zurück zum Start');
    stay.style.display = mode === 'done' ? 'none' : 'block';
    if (mode === 'warn') text.textContent = T('kio.warn', 'Bist du noch da? In {n} Sekunden geht es zurück zum Start.', { n: left });
    if (mode === 'done') text.textContent = T('kio.done', 'Fertig – in {n} Sekunden geht es zurück zum Start.', { n: left });
  }
  function countdown(m, seconds) {
    mode = m;
    left = seconds;
    box.style.display = 'flex';
    label();
    clearInterval(tick);
    tick = setInterval(() => { left -= 1; if (left <= 0) { clearInterval(tick); home(); } else label(); }, 1000);
    (m === 'done' ? back : stay).focus();
  }
  function arm() {
    clearTimeout(idle);
    idle = setTimeout(() => {
      const busy = document.getElementById('busy');
      if (busy && !busy.hidden) { arm(); return; }   // Verarbeitung läuft: nicht drängen
      countdown('warn', WARN_S);
    }, IDLE_MS);
  }
  stay.addEventListener('click', () => { clearInterval(tick); mode = ''; box.style.display = 'none'; arm(); });
  for (const ev of ['pointerdown', 'keydown', 'touchstart', 'change']) {
    document.addEventListener(ev, () => { if (mode === '') arm(); }, { capture: true, passive: true });
  }
  // Endzustand erkennen: invite.html ersetzt #intro durch die Schlussmeldung (finish)
  function watchDone() {
    new MutationObserver((_, obs) => {
      if (!document.getElementById('intro') && mode !== 'done') {
        obs.disconnect();
        clearTimeout(idle);
        countdown('done', DONE_S);
      }
    }).observe(document.body, { childList: true, subtree: true });
  }
  function start() {
    document.body.append(cancel, box);
    label();
    if (window.psOnLang) window.psOnLang(label);
    watchDone();
    arm();
  }
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
}());
