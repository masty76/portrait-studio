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
// Reine Funktionen framingHints(), backCameras(), pickLens(), announceStep() sind mit node getestet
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

  function supported() {
    return typeof window !== 'undefined' && window.isSecureContext && !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  }

  // container: leeres Element. onCapture(file) bekommt das Foto, onClose() beim Abbrechen.
  async function start(container, onCapture, onClose) {
    let facing = 'environment', stream = null, timer = null, busy = false, cams = [], lens = '';
    const KEY = 'livecamLens';
    const saved = () => { try { return localStorage.getItem(KEY) || ''; } catch (e) { return ''; } };
    const detector = ('FaceDetector' in window) ? new window.FaceDetector({ fastMode: true, maxDetectedFaces: 2 }) : null;
    const mk = (tag, props = {}) => Object.assign(document.createElement(tag), props);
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
    const ann = newAnnouncer();
    const shoot = mk('button', { type: 'button', textContent: tr('lc.shoot', '📸 Auslösen') });
    const flip = mk('button', { type: 'button', className: 'secondary', textContent: tr('lc.flip', '🔄 Kamera wechseln') });
    const lensBtn = mk('button', { type: 'button', className: 'secondary', textContent: tr('lc.lens', '🔭 Objektiv wechseln'), hidden: true });
    const cancel = mk('button', { type: 'button', className: 'secondary', textContent: tr('lc.cancel', 'Abbrechen') });
    const stage = mk('div', { className: 'livecam-stage' });
    stage.append(video, frame);
    wrap.append(stage, hint, sr, shoot, lensBtn, flip, cancel);
    container.replaceChildren(wrap);

    const small = mk('canvas');
    const sctx = small.getContext('2d', { willReadFrequently: true });

    function stop() {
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
      try {
        stream = await getStream();
        if (await chooseLens()) { stop(); stream = await getStream(); }
        await zoomOne();
        lensLabel();
      } catch (e) {
        hint.textContent = tr('lc.unavailable', 'Kamera nicht verfügbar ({err}). Bitte „Abbrechen“ und Foto normal aufnehmen.', { err: e.name || 'Error' });
        hint.className = 'livecam-hint err';
        hint.setAttribute('role', 'alert');   // Fehler sofort ansagen
        return;
      }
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
            msgs.push(...framingHints(b ? { x: b.x, y: b.y, width: b.width, height: b.height } : null, small.width, small.height, facing === 'user'));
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
    cancel.onclick = () => { stop(); container.replaceChildren(); if (onClose) onClose(); };
    await open();
  }

  if (typeof window !== 'undefined') window.livecam = { supported, start, framingHints, backCameras, pickLens, announceStep, newAnnouncer };
  if (typeof module !== 'undefined') module.exports = { framingHints, backCameras, pickLens, announceStep, newAnnouncer, F };
})();
