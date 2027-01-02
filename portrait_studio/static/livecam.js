// SP-09: Live-Kamera mit Führung im Browser (getUserMedia). Nur in sicherem Kontext (HTTPS oder localhost) –
// sonst bleibt die normale Foto-Aufnahme (<input capture>), die überall funktioniert.
//
// Zeigt das Kamerabild mit Rahmen (Kopf-Oval), prüft ~2× pro Sekunde grob Licht/Schärfe (precheck.analyze, gleiche
// Regeln wie die Vorprüfung: Helligkeit über das GANZE Bild, nie über die Hautfarbe) und – wo der Browser einen
// Gesichtsdetektor hat (Shape Detection API) – Lage und Größe des Gesichts ("näher", "weiter weg", "nach links" …).
// Auslösen erzeugt ein JPEG in voller Kameraauflösung und übergibt es wie ein normales Foto (onCapture(file)).
// Keine Bilder verlassen den Browser, bevor ausgelöst und bestätigt wurde.
//
// Objektiv (v1.9.0): Handys mit mehreren Rückkameras liefern bei facingMode "environment" oft das Ultraweitwinkel
// (verzerrt Gesichter). Nach der Kamera-Freigabe (erst dann kennt der Browser die Namen) wählt pickLens() die
// Hauptkamera; „Objektiv wechseln“ schaltet durch alle Rückkameras, die Wahl merkt sich der Browser (localStorage).
// Unterstützt die Kamera Zoom und steht sie unter 1×, wird 1× eingestellt.
//
// Barrierefreiheit (SP-72, WCAG 4.1.3/2.5.8): Die sichtbare Hinweiszeile wechselt alle 0,5 s – das wäre für
// Screenreader eine Flut. Angesagt wird darum über eine eigene, unsichtbare Statuszeile (aria-live="polite"), gedrosselt
// mit announceStep(): ein Hinweis erst, wenn er ~1 s gleich bleibt, höchstens alle 2,5 s, nie zweimal hintereinander.
// So hört eine blinde oder sehbehinderte Person z. B. „Näher herangehen“ und dann „Gesicht erkannt – passt“.
// Kamerafehler werden sofort als Alarm (role="alert") angesagt. Videobild hat eine Beschriftung, der Rahmen ist Deko.
//
// Kamera-Freigabe (SP-92): Vor der Frage des Browsers erklärt ein Satz, was gleich kommt (askFirst) – nur, wenn die
// Freigabe nicht schon erteilt ist. Scheitert der Start, nennt cameraProblem() die Ursache (abgelehnt, weggetippt, vom
// System gesperrt, belegt, keine Kamera) und die Seite zeigt den Weg zur Freigabe je Gerät + „Erneut versuchen“.
// Schräg gehaltenes Handy (SP-94): wechseln „näher“ und „weiter weg“ schnell hin und her, zeigt tiltStep() stattdessen
// „Handy senkrecht und ruhig halten“.
//
// Reine Funktionen framingHints(), backCameras(), pickLens(), announceStep(), cameraProblem(), permissionPlace(),
// sizeOf(), tiltStep() sind mit node getestet
// (tests/test_livecam_js.py).
(function () {
  // SP-58b: Übersetzung über i18n.js (falls geladen); ohne window/psT bleibt der deutsche Text (node-Tests)
  const tr = (k, de, v) => (typeof window !== 'undefined' && window.psT) ? window.psT(k, de, v)
    : String(de).replace(/\{(\w+)\}/g, (m, x) => (v && x in v ? String(v[x]) : m));
  // Zielbereich für das Gesicht im Bild (Anteile der Bildhöhe/-breite): Kopf + Schultern wie im Portrait
  const F = { cxMin: 0.38, cxMax: 0.62, cyMin: 0.25, cyMax: 0.50, hMin: 0.22, hMax: 0.45 };

  // box: {x, y, width, height} des Gesichts in Pixeln eines Bildes w×h. Rückgabe: Liste von Hinweisen (Text).
  // Formuliert für die Person, die fotografiert (zweite Person, Rückkamera – Anleitung der Einladungsseite).
  function framingHints(box, w, h, mirrored) {
    if (!box) return [tr('lc.noface', 'Kein Gesicht im Bild – Person in den Rahmen holen.')];
    const cx = (box.x + box.width / 2) / w, cy = (box.y + box.height / 2) / h, fh = box.height / h;
    const out = [];
    if (fh < F.hMin) out.push(tr('lc.closer', 'Näher herangehen.'));
    else if (fh > F.hMax) out.push(tr('lc.further', 'Etwas weiter weg gehen – Schultern sollen ins Bild.'));
    let left = cx < F.cxMin, right = cx > F.cxMax;
    if (mirrored) [left, right] = [right, left];
    if (left) out.push(tr('lc.left', 'Kamera etwas nach links schwenken.'));
    else if (right) out.push(tr('lc.right', 'Kamera etwas nach rechts schwenken.'));
    if (cy < F.cyMin) out.push(tr('lc.lower', 'Kamera etwas tiefer halten (Augenhöhe).'));
    else if (cy > F.cyMax) out.push(tr('lc.higher', 'Kamera etwas höher halten (Augenhöhe).'));
    return out;
  }

  // Rückkameras aus enumerateDevices(): Videoeingänge ohne Frontkamera-Namen. Ohne Namen (keine Freigabe) -> alle.
  const FRONT = /front|user|vorder|facing front|selfie|facetime/i;
  function backCameras(devices) {
    return (devices || []).filter(d => d.kind === 'videoinput' && !FRONT.test(d.label || ''));
  }

  // Hauptkamera wählen: gemerkte Wahl > Name ohne Ultraweitwinkel/Tele/Makro/Tiefe, kleinste Kameranummer
  // (Android "camera2 0, facing back" = Hauptkamera; iOS "Back Camera"/"Rückkamera"). Rückgabe: deviceId oder ''.
  const AVOID = /ultra|0[.,]5|weitwinkel|wide angle|tele|zoom|macro|makro|depth|tiefe|infrared|ir camera/i;
  const VIRTUAL = /dual|triple/i;   // iOS-Sammelkameras: können auf 0,5× starten -> nur, wenn nichts Besseres da ist
  function pickLens(cams, saved) {
    if (!cams || !cams.length) return '';
    if (saved && cams.some(c => c.deviceId === saved)) return saved;
    // letzte Zahl im Namen ("camera2 0, facing back" -> 0); ohne Zahl hinten anstellen
    const num = (l) => { const m = /(\d+)(?!.*\d)/.exec(l || ''); return m ? +m[1] : 99; };
    const score = (c) => (AVOID.test(c.label) ? 100 : 0) + (VIRTUAL.test(c.label) ? 50 : 0) + num(c.label);
    return cams.slice().sort((a, b) => score(a) - score(b))[0].deviceId;
  }

  // Ansage-Drossel (SP-72). st: {cand, since, said, at} (Startwert newAnnouncer()), text: aktueller Hinweis,
  // now: Zeit in ms. Rückgabe: anzusagender Text oder null.
  const STABLE_MS = 1000, GAP_MS = 2500;
  function newAnnouncer() { return { cand: '', since: 0, said: '', at: -Infinity }; }
  function announceStep(st, text, now) {
    if (text !== st.cand) { st.cand = text; st.since = now; return null; }   // neu -> erst abwarten, ob er bleibt
    if (!text || text === st.said || now - st.since < STABLE_MS || now - st.at < GAP_MS) return null;
    st.said = text; st.at = now;
    return text;
  }

  // SP-92: Ursache eines getUserMedia-Fehlers. Chrome unterscheidet nur im Text („… by system“, „… dismissed“).
  function cameraProblem(name, message) {
    const m = String(message || '');
    if (/NotAllowed|PermissionDenied|Security/.test(name || '')) {
      if (/system/i.test(m)) return 'system';
      return /dismiss/i.test(m) ? 'dismissed' : 'denied';
    }
    if (/NotReadable|TrackStart|Abort/.test(name || '')) return 'busy';
    if (/NotFound|DevicesNotFound|Overconstrained/.test(name || '')) return 'missing';
    return 'other';
  }
  // Wo wird die Freigabe erteilt? iPadOS meldet sich als Mac -> an den Berührungspunkten erkennbar.
  function permissionPlace(ua, touchPoints) {
    const u = String(ua || '');
    if (/iPhone|iPad|iPod/.test(u) || (/Macintosh/.test(u) && touchPoints > 1)) return /CriOS|FxiOS|EdgiOS/.test(u) ? 'ios_app' : 'ios';
    return /Android/.test(u) ? 'android' : 'desktop';
  }
  function problemText(kind, place, err) {
    if (kind === 'busy') return tr('lc.busy', 'Die Kamera wird gerade von einer anderen App benutzt. Bitte andere Apps mit Kamera schließen und erneut versuchen.');
    if (kind === 'missing') return tr('lc.missing', 'An diesem Gerät wurde keine passende Kamera gefunden.');
    if (kind === 'dismissed') return tr('lc.dismissed', 'Die Kamera wurde noch nicht erlaubt. Bitte „Erneut versuchen“ und dann „Erlauben“ antippen.');
    if (kind === 'system' && place !== 'ios') return tr('lc.system', 'Das Gerät erlaubt diesem Browser keine Kamera. In den Einstellungen des Geräts beim Browser die Kamera erlauben, dann erneut versuchen.');
    if (kind === 'denied' || kind === 'system') {
      if (place === 'ios') return tr('lc.denied_ios', 'Die Kamera ist für diese Seite gesperrt. In der Adresszeile auf das Seitensymbol tippen, „Website-Einstellungen“ öffnen, Kamera auf „Erlauben“ stellen und die Seite neu laden. Hilft das nicht: in den iPhone-Einstellungen bei Safari die Kamera erlauben und Safari ganz schließen und neu öffnen.');
      if (place === 'ios_app') return tr('lc.denied_ios_app', 'Die Kamera ist für diesen Browser gesperrt. In den iPhone-Einstellungen diesen Browser suchen, „Kamera“ einschalten und die Seite neu laden.');
      if (place === 'android') return tr('lc.denied_android', 'Die Kamera ist für diese Seite gesperrt. Auf das Symbol links neben der Adresse tippen, „Berechtigungen“ öffnen, Kamera erlauben und erneut versuchen.');
      return tr('lc.denied_desktop', 'Die Kamera ist für diese Seite gesperrt. Auf das Symbol links neben der Adresse klicken, die Kamera erlauben und erneut versuchen.');
    }
    return tr('lc.unavailable', 'Kamera nicht verfügbar ({err}).', { err });
  }

  // SP-94: zu klein -> 'near' (näher heran), zu groß -> 'far', sonst ''.
  function sizeOf(box, h) {
    if (!box) return '';
    const fh = box.height / h;
    return fh < F.hMin ? 'near' : (fh > F.hMax ? 'far' : '');
  }
  // Wechselt die Größe mindestens 2× zwischen near und far innerhalb von 6 s, gilt das Handy 3 s lang als schräg gehalten.
  const TILT_WINDOW = 6000, TILT_HOLD = 3000;
  function newTilt() { return { last: '', flips: [], until: -Infinity }; }
  function tiltStep(st, size, now) {
    if (size) {
      if (st.last && st.last !== size) st.flips.push(now);
      st.last = size;
    }
    st.flips = st.flips.filter(t => now - t <= TILT_WINDOW);
    if (st.flips.length >= 2) { st.until = now + TILT_HOLD; st.flips = []; st.last = size || st.last; }
    return now < st.until;
  }

  function supported() {
    return typeof window !== 'undefined' && window.isSecureContext && !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  }

  // SP-92: Freigabe ankündigen. true = weiter (Browser darf fragen), false = abgebrochen. Entfällt, wenn schon erlaubt.
  // Ist sie bereits abgelehnt, fragt der Browser nicht mehr -> gleich weiter, open() zeigt dann den Weg zur Freigabe.
  async function askFirst(container, mk) {
    try {
      const p = await navigator.permissions.query({ name: 'camera' });
      if (p.state === 'granted' || p.state === 'denied') return true;
    } catch (e) { /* ältere Browser kennen die Abfrage nicht -> ankündigen */ }
    return new Promise((resolve) => {
      const text = mk('p', { id: 'livecam-ask', textContent: tr('lc.ask', 'Gleich fragt der Browser, ob diese Seite die Kamera benutzen darf. Bitte „Erlauben“ antippen. Das Bild bleibt auf dem Gerät, bis das Foto ausgelöst ist.') });
      const go = mk('button', { type: 'button', textContent: tr('lc.ask_go', 'Weiter') });
      const no = mk('button', { type: 'button', className: 'secondary', textContent: tr('lc.cancel', 'Abbrechen') });
      go.setAttribute('aria-describedby', 'livecam-ask');
      go.onclick = () => resolve(true);
      no.onclick = () => resolve(false);
      const box = mk('div', { className: 'livecam' });
      box.append(text, go, no);
      container.replaceChildren(box);
      go.focus();
    });
  }

  // container: leeres Element. onCapture(file) bekommt das Foto, onClose() beim Abbrechen.
  async function start(container, onCapture, onClose) {
    let facing = 'environment', stream = null, timer = null, busy = false, cams = [], lens = '', run = 0;
    const KEY = 'livecamLens';
    const saved = () => { try { return localStorage.getItem(KEY) || ''; } catch (e) { return ''; } };
    const detector = ('FaceDetector' in window) ? new window.FaceDetector({ fastMode: true, maxDetectedFaces: 2 }) : null;
    const mk = (tag, props = {}) => Object.assign(document.createElement(tag), props);
    if (!await askFirst(container, mk)) { container.replaceChildren(); if (onClose) onClose(); return; }
    const wrap = mk('div', { className: 'livecam' });
    const video = mk('video', { autoplay: true, muted: true, playsInline: true });
    video.setAttribute('playsinline', '');
    video.setAttribute('aria-label', tr('lc.video', 'Kamerabild mit Rahmen für Kopf und Schultern'));
    const frame = mk('div', { className: 'livecam-frame' });
    frame.setAttribute('aria-hidden', 'true');
    const hint = mk('p', { className: 'livecam-hint', textContent: tr('lc.starting', 'Kamera wird gestartet …') });
    // Unsichtbare Statuszeile für Screenreader (gedrosselt, siehe announceStep)
    const sr = mk('p', { className: 'sr-only' });
    sr.setAttribute('role', 'status');
    sr.setAttribute('aria-live', 'polite');
    const ann = newAnnouncer(), tilt = newTilt();
    const retry = mk('button', { type: 'button', textContent: tr('lc.retry', '↻ Erneut versuchen'), hidden: true });
    const shoot = mk('button', { type: 'button', textContent: tr('lc.shoot', '📸 Auslösen') });
    const flip = mk('button', { type: 'button', className: 'secondary', textContent: tr('lc.flip', '🔄 Kamera wechseln') });
    const lensBtn = mk('button', { type: 'button', className: 'secondary', textContent: tr('lc.lens', '🔭 Objektiv wechseln'), hidden: true });
    const cancel = mk('button', { type: 'button', className: 'secondary', textContent: tr('lc.cancel', 'Abbrechen') });
    const stage = mk('div', { className: 'livecam-stage' });
    stage.append(video, frame);
    wrap.append(stage, hint, sr, retry, shoot, lensBtn, flip, cancel);
    container.replaceChildren(wrap);

    const small = mk('canvas');
    const sctx = small.getContext('2d', { willReadFrequently: true });

    function stop() {
      run++;   // ein noch laufender Kamerastart gehört damit nicht mehr dazu (siehe open)
      clearInterval(timer); timer = null;
      if (stream) stream.getTracks().forEach(t => t.stop());
      stream = null;
    }
    const size = { width: { ideal: 1920 }, height: { ideal: 1440 } };
    async function getStream() {
      if (facing === 'environment' && lens) {
        try { return await navigator.mediaDevices.getUserMedia({ video: { deviceId: { exact: lens }, ...size }, audio: false }); }
        catch (e) { lens = ''; }   // Kamera weg/gesperrt -> Standard
      }
      return navigator.mediaDevices.getUserMedia({ video: { facingMode: facing, ...size }, audio: false });
    }
    // Nach der ersten Freigabe Rückkameras ermitteln und, falls der Browser nicht die Hauptkamera gewählt hat, wechseln.
    async function chooseLens() {
      if (facing !== 'environment' || !navigator.mediaDevices.enumerateDevices) return false;
      try { cams = backCameras(await navigator.mediaDevices.enumerateDevices()); } catch (e) { cams = []; }
      lensBtn.hidden = cams.length < 2;
      if (lens || cams.length < 2) return false;
      const want = pickLens(cams, saved());
      const cur = stream && stream.getVideoTracks()[0] && stream.getVideoTracks()[0].getSettings().deviceId;
      if (!want || want === cur) { lens = cur || want; return false; }
      lens = want;
      return true;
    }
    // Steht die Kamera auf < 1× Zoom (Weitwinkel), auf 1× stellen – wo der Browser Zoom kann.
    async function zoomOne() {
      const t = stream && stream.getVideoTracks()[0];
      const cap = t && t.getCapabilities ? t.getCapabilities() : {};
      const cur = t && t.getSettings ? t.getSettings().zoom : undefined;
      if (cap.zoom && cap.zoom.min < 1 && cap.zoom.max >= 1 && cur !== undefined && cur < 1) {
        try { await t.applyConstraints({ advanced: [{ zoom: 1 }] }); } catch (e) { /* optional */ }
      }
    }
    function lensLabel() {
      const i = cams.findIndex(c => c.deviceId === lens);
      lensBtn.textContent = tr('lc.lens', '🔭 Objektiv wechseln') + (i >= 0 ? ` (${i + 1}/${cams.length})` : '');
    }
    async function open() {
      stop();
      let mine = run;
      // Kommt das Kamerabild erst nach „Abbrechen“ oder „Kamera wechseln“, sofort wieder ausschalten – sonst bliebe
      // die Kamera im Hintergrund an.
      const take = async () => {
        const s = await getStream();
        if (mine !== run) { s.getTracks().forEach(t => t.stop()); return false; }
        stream = s;
        return true;
      };
      try {
        if (!await take()) return;
        const change = await chooseLens();
        if (mine !== run) return;
        if (change) { stop(); mine = run; if (!await take()) return; }
        await zoomOne();
        if (mine !== run) return;
        lensLabel();
      } catch (e) {
        if (mine !== run) return;
        const place = permissionPlace(navigator.userAgent, navigator.maxTouchPoints || 0);
        hint.setAttribute('role', 'alert');   // Fehler sofort ansagen
        hint.className = 'livecam-hint err';
        hint.textContent = problemText(cameraProblem(e.name, e.message), place, e.name || 'Error') + ' '
          + tr('lc.else', 'Oder „Abbrechen“ und das Foto normal aufnehmen.');
        stage.hidden = shoot.hidden = lensBtn.hidden = true;
        retry.hidden = false;
        return;
      }
      hint.removeAttribute('role');
      stage.hidden = shoot.hidden = false; retry.hidden = true;
      video.srcObject = stream;
      stage.classList.toggle('mirror', facing === 'user');  // Selfie-Ansicht spiegeln (wie ein Spiegel)
      timer = setInterval(tick, 500);
    }
    async function tick() {
      if (busy || !video.videoWidth) return;
      busy = true;
      try {
        const W = video.videoWidth, H = video.videoHeight, s = Math.min(1, 320 / Math.max(W, H));
        small.width = Math.round(W * s); small.height = Math.round(H * s);
        sctx.drawImage(video, 0, 0, small.width, small.height);
        const px = sctx.getImageData(0, 0, small.width, small.height).data;
        const msgs = [];
        // Licht/Schärfe wie die Vorprüfung; Schärfe-Schwelle gilt für 512 px -> bei 320 px nur grob, daher nur Licht
        const r = window.precheckAnalyze ? window.precheckAnalyze(px, small.width, small.height, W, H, null) : { hints: [] };
        for (const x of r.hints) if (x.code === 'too_dark' || x.code === 'too_bright' || x.code === 'low_resolution') msgs.push(x.text + ' ' + x.tip);
        if (detector) {
          try {
            const faces = await detector.detect(small);
            if (faces.length > 1) msgs.push(tr('lc.one', 'Nur eine Person ins Bild.'));
            const b = faces[0] && faces[0].boundingBox;
            const face = b ? { x: b.x, y: b.y, width: b.width, height: b.height } : null;
            const fr = framingHints(face, small.width, small.height, facing === 'user');
            const size = sizeOf(face, small.height);
            if (tiltStep(tilt, size, Date.now())) {   // SP-94: statt „näher“/„weiter weg“ im Wechsel
              if (size) fr.shift();                    // der Größenhinweis steht immer an erster Stelle
              fr.unshift(tr('lc.tilt', 'Handy senkrecht und ruhig halten.'));
            }
            msgs.push(...fr);
          } catch (e) { /* Detektor optional */ }
        }
        hint.textContent = msgs.length ? msgs.slice(0, 2).join(' ') : (detector ? tr('lc.ok', '✔ Gesicht erkannt – passt, jetzt auslösen.') : tr('lc.ok_nodetect', 'Kopf in das Oval, Schultern im Bild – dann auslösen.'));
        const say = announceStep(ann, hint.textContent.replace(/^✔\s*/, ''), Date.now());
        if (say) sr.textContent = say;
        hint.className = 'livecam-hint ' + (msgs.length ? 'warn' : 'ok');
        frame.classList.toggle('good', !msgs.length && !!detector);
      } finally { busy = false; }
    }
    shoot.onclick = () => {
      if (!video.videoWidth) return;
      const c = mk('canvas'); c.width = video.videoWidth; c.height = video.videoHeight;
      c.getContext('2d').drawImage(video, 0, 0);   // unverspiegelt: so wie andere die Person sehen
      c.toBlob((blob) => {
        if (!blob) return;
        stop();
        container.replaceChildren();
        onCapture(new File([blob], 'kamera.jpg', { type: 'image/jpeg' }));
      }, 'image/jpeg', 0.92);
    };
    lensBtn.onclick = () => {
      if (cams.length < 2) return;
      const i = cams.findIndex(c => c.deviceId === lens);
      lens = cams[(i + 1) % cams.length].deviceId;
      try { localStorage.setItem(KEY, lens); } catch (e) { /* privat-Modus */ }
      open();
    };
    flip.onclick = () => { lensBtn.hidden = true; facing = facing === 'environment' ? 'user' : 'environment'; open(); };
    retry.onclick = () => { retry.hidden = true; hint.removeAttribute('role'); hint.className = 'livecam-hint'; hint.textContent = tr('lc.starting', 'Kamera wird gestartet …'); open(); };
    cancel.onclick = () => { stop(); container.replaceChildren(); if (onClose) onClose(); };
    await open();
  }

  if (typeof window !== 'undefined') window.livecam = { supported, start, framingHints, backCameras, pickLens, announceStep, newAnnouncer, cameraProblem, permissionPlace, problemText, sizeOf, tiltStep, newTilt };
  if (typeof module !== 'undefined') module.exports = { framingHints, backCameras, pickLens, announceStep, newAnnouncer, cameraProblem, permissionPlace, problemText, sizeOf, tiltStep, newTilt, F };
})();
