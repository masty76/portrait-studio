// SP-09: Live-Kamera mit Führung im Browser (getUserMedia). Nur in sicherem Kontext (HTTPS oder localhost) –
// sonst bleibt die normale Foto-Aufnahme (<input capture>), die überall funktioniert.
//
// Zeigt das Kamerabild mit Rahmen (Kopf-Oval), prüft ~2× pro Sekunde grob Licht/Schärfe (precheck.analyze, gleiche
// Regeln wie die Vorprüfung: Helligkeit über das GANZE Bild, nie über die Hautfarbe) und – wo der Browser einen
// Gesichtsdetektor hat (Shape Detection API) – Lage und Größe des Gesichts ("näher", "weiter weg", "nach links" …).
// Auslösen erzeugt ein JPEG in voller Kameraauflösung und übergibt es wie ein normales Foto (onCapture(file)).
// Keine Bilder verlassen den Browser, bevor ausgelöst und bestätigt wurde.
//
// Reine Funktion framingHints() ist mit node getestet (tests/test_precheck_js.py).
(function () {
  // Zielbereich für das Gesicht im Bild (Anteile der Bildhöhe/-breite): Kopf + Schultern wie im Portrait
  const F = { cxMin: 0.38, cxMax: 0.62, cyMin: 0.25, cyMax: 0.50, hMin: 0.22, hMax: 0.45 };

  // box: {x, y, width, height} des Gesichts in Pixeln eines Bildes w×h. Rückgabe: Liste von Hinweisen (Text).
  // Formuliert für die Person, die fotografiert (zweite Person, Rückkamera – Anleitung der Einladungsseite).
  function framingHints(box, w, h, mirrored) {
    if (!box) return ['Kein Gesicht im Bild – Person in den Rahmen holen.'];
    const cx = (box.x + box.width / 2) / w, cy = (box.y + box.height / 2) / h, fh = box.height / h;
    const out = [];
    if (fh < F.hMin) out.push('Näher herangehen.');
    else if (fh > F.hMax) out.push('Etwas weiter weg gehen – Schultern sollen ins Bild.');
    let left = cx < F.cxMin, right = cx > F.cxMax;
    if (mirrored) [left, right] = [right, left];
    if (left) out.push('Kamera etwas nach links schwenken.');
    else if (right) out.push('Kamera etwas nach rechts schwenken.');
    if (cy < F.cyMin) out.push('Kamera etwas tiefer halten (Augenhöhe).');
    else if (cy > F.cyMax) out.push('Kamera etwas höher halten (Augenhöhe).');
    return out;
  }

  function supported() {
    return typeof window !== 'undefined' && window.isSecureContext && !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  }

  // container: leeres Element. onCapture(file) bekommt das Foto, onClose() beim Abbrechen.
  async function start(container, onCapture, onClose) {
    let facing = 'environment', stream = null, timer = null, busy = false;
    const detector = ('FaceDetector' in window) ? new window.FaceDetector({ fastMode: true, maxDetectedFaces: 2 }) : null;
    const mk = (tag, props = {}) => Object.assign(document.createElement(tag), props);
    const wrap = mk('div', { className: 'livecam' });
    const video = mk('video', { autoplay: true, muted: true, playsInline: true });
    video.setAttribute('playsinline', '');
    const frame = mk('div', { className: 'livecam-frame' });
    const hint = mk('p', { className: 'livecam-hint', textContent: 'Kamera wird gestartet …' });
    const shoot = mk('button', { type: 'button', textContent: '📸 Auslösen' });
    const flip = mk('button', { type: 'button', className: 'secondary', textContent: '🔄 Kamera wechseln' });
    const cancel = mk('button', { type: 'button', className: 'secondary', textContent: 'Abbrechen' });
    const stage = mk('div', { className: 'livecam-stage' });
    stage.append(video, frame);
    wrap.append(stage, hint, shoot, flip, cancel);
    container.replaceChildren(wrap);

    const small = mk('canvas');
    const sctx = small.getContext('2d', { willReadFrequently: true });

    function stop() {
      clearInterval(timer); timer = null;
      if (stream) stream.getTracks().forEach(t => t.stop());
      stream = null;
    }
    async function open() {
      stop();
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: facing, width: { ideal: 1920 }, height: { ideal: 1440 } }, audio: false });
      } catch (e) {
        hint.textContent = 'Kamera nicht verfügbar (' + (e.name || 'Fehler') + '). Bitte „Abbrechen“ und Foto normal aufnehmen.';
        hint.className = 'livecam-hint err';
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
            if (faces.length > 1) msgs.push('Nur eine Person ins Bild.');
            const b = faces[0] && faces[0].boundingBox;
            msgs.push(...framingHints(b ? { x: b.x, y: b.y, width: b.width, height: b.height } : null, small.width, small.height, facing === 'user'));
          } catch (e) { /* Detektor optional */ }
        }
        hint.textContent = msgs.length ? msgs.slice(0, 2).join(' ') : (detector ? '✔ Passt – jetzt auslösen.' : 'Kopf in das Oval, Schultern im Bild – dann auslösen.');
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
    flip.onclick = () => { facing = facing === 'environment' ? 'user' : 'environment'; open(); };
    cancel.onclick = () => { stop(); container.replaceChildren(); if (onClose) onClose(); };
    await open();
  }

  if (typeof window !== 'undefined') window.livecam = { supported, start, framingHints };
  if (typeof module !== 'undefined') module.exports = { framingHints, F };
})();
