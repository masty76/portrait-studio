// SP-21: Grobe Prüfung des Fotos im Browser, BEVOR es hochgeladen wird.
// Zweck: offensichtliche Probleme (zu klein, unscharf, sehr dunkel/hell, kein Gesicht) sofort zeigen –
// spart Wartezeit (Server ~6 s) und Datenvolumen. Die verbindliche Prüfung macht weiterhin der Server
// (pipeline/quality.py); diese hier blockiert nie, sie bietet "Neu aufnehmen" oder "Trotzdem verwenden".
//
// Fairness (CLAUDE.md, ADR-016): Helligkeit wird über das GANZE Foto beurteilt, nie über die Gesichts-/Hautfarbe.
// "Sehr dunkel" heißt: auch die hellsten Stellen des Fotos sind dunkel (= wirklich unterbelichtet).
//
// Eingabe: File/Blob. Ausgabe: Promise<{hints: [{code, text, tip}], info: {...}}>. Kann das Bild nicht dekodiert
// werden (z. B. HEIC in manchen Browsern), gibt es keine Hinweise (Server prüft).
// Schwellen: Schärfe kalibriert am Testkorpus (scharfe Fotos ≥ 595, Weichzeichner σ=1.5 px bei 512 px ≤ 62).
(function () {
  const MAX_SIDE = 512;
  const T = { minSide: 480, blur: 80, darkHi: 0.25, brightClip: 0.5 };

  async function decode(file) {
    if (window.createImageBitmap) {
      try { return await createImageBitmap(file, { imageOrientation: 'from-image' }); } catch (e) { /* Fallback */ }
    }
    return await new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
      img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('decode')); };
      img.src = url;
    });
  }

  // Laplace-Antwort; Mittel der Varianz über die 25 % kontrastreichsten 16er-Blöcke im mittleren Bereich
  // (dort ist meist das Gesicht; unscharfer Hintergrund/Bokeh soll nicht als "unscharf" zählen).
  function sharpness(gray, w, h) {
    const x0 = Math.floor(w / 4), x1 = Math.floor(w * 3 / 4), y0 = Math.floor(h / 6), y1 = Math.floor(h * 5 / 6);
    const bs = 16, vars = [];
    for (let by = y0 + 1; by + bs < y1 - 1; by += bs) {
      for (let bx = x0 + 1; bx + bs < x1 - 1; bx += bs) {
        let s = 0, s2 = 0;
        for (let y = by; y < by + bs; y++) {
          for (let x = bx; x < bx + bs; x++) {
            const i = y * w + x;
            const l = gray[i - 1] + gray[i + 1] + gray[i - w] + gray[i + w] - 4 * gray[i];
            s += l; s2 += l * l;
          }
        }
        const n = bs * bs;
        vars.push(s2 / n - (s / n) ** 2);
      }
    }
    if (!vars.length) return Infinity;
    vars.sort((a, b) => b - a);
    const top = vars.slice(0, Math.max(1, Math.floor(vars.length / 4)));
    return top.reduce((a, b) => a + b, 0) / top.length;
  }

  async function faces(bitmapOrCanvas) {
    // Shape Detection API (v. a. Chrome/Android) – wo nicht vorhanden: keine Aussage
    if (!('FaceDetector' in window)) return null;
    try { return (await new window.FaceDetector({ fastMode: true, maxDetectedFaces: 3 }).detect(bitmapOrCanvas)).length; }
    catch (e) { return null; }
  }

  // SP-58b: Übersetzung über i18n.js (falls geladen); ohne window/psT bleibt der deutsche Text (node-Tests)
  const tr = (k, de, v) => (typeof window !== 'undefined' && window.psT) ? window.psT(k, de, v)
    : String(de).replace(/\{(\w+)\}/g, (m, x) => (v && x in v ? String(v[x]) : m));

  // Reine Auswertung (ohne DOM, in tests/js/precheck_check.js mit node getestet):
  // px = RGBA-Pixel des auf ≤ 512 px verkleinerten Bildes (w×h), W×H = Originalgröße, nFaces = null (unbekannt) | Zahl.
  function analyze(px, w, h, W, H, nFaces) {
    const hints = [];
    const add = (code, text, tip) => hints.push({ code, text, tip });
    const gray = new Float32Array(w * h);
    const hist = new Uint32Array(256);
    let clipped = 0;
    for (let i = 0, j = 0; i < px.length; i += 4, j++) {
      const g = 0.299 * px[i] + 0.587 * px[i + 1] + 0.114 * px[i + 2];
      gray[j] = g; hist[Math.min(255, g | 0)]++;
      if (g >= 250) clipped++;
    }
    // 98-%-Quantil = "hellste Stellen" des ganzen Fotos (wie der Server, normalize.highlight_level)
    let acc = 0, hi = 255;
    for (let v = 0; v < 256; v++) { acc += hist[v]; if (acc >= 0.98 * w * h) { hi = v; break; } }
    const sharp = sharpness(gray, w, h);
    const info = { decoded: true, width: W, height: H, highlight: +(hi / 255).toFixed(3), sharpness: Math.round(sharp),
                   clipped: +(clipped / (w * h)).toFixed(3), faces: nFaces };

    if (Math.min(W, H) < T.minSide)
      add('low_resolution', tr('pc.low_res.text', 'Das Foto ist sehr klein ({w}×{h} Pixel).', { w: W, h: H }), tr('pc.low_res.tip', 'Bitte mit der Kamera neu aufnehmen statt einen Ausschnitt oder ein Vorschaubild zu verwenden.'));
    if (sharp < T.blur)
      add('blurry', tr('pc.blurry.text', 'Das Foto wirkt unscharf.'), tr('q.blurry.tip', 'Handy ruhig halten, kurz auf das Gesicht tippen (scharf stellen), Linse abwischen.'));
    if (hi / 255 < T.darkHi)
      add('too_dark', tr('pc.too_dark.text', 'Das Foto ist insgesamt sehr dunkel.'), tr('q.too_dark.tip', 'Mehr Licht: Gesicht zum Fenster drehen oder Licht einschalten.'));
    if (clipped / (w * h) > T.brightClip)
      add('too_bright', tr('pc.too_bright.text', 'Große Teile des Fotos sind überbelichtet.'), tr('q.too_bright.tip', 'Direkte Sonne und Blitz vermeiden, in den Schatten oder ans Fenster gehen.'));
    if (nFaces === 0)
      add('no_face', tr('q.no_face.text', 'Es wurde kein Gesicht erkannt.'), tr('q.no_face.tip', 'Gesicht gerade in die Kamera, nicht verdeckt (Haare, Hand, Maske).'));
    else if (nFaces > 1)
      add('multiple_faces', tr('pc.multi.text', '{n} Gesichter erkannt.', { n: nFaces }), tr('q.multiple_faces.tip', 'Bitte allein im Bild sein.'));
    return { hints, info };
  }

  async function precheck(file) {
    let img;
    try { img = await decode(file); } catch (e) { return { hints: [], info: { decoded: false } }; }
    const W = img.width, H = img.height;
    const s = Math.min(1, MAX_SIDE / Math.max(W, H));
    const w = Math.max(1, Math.round(W * s)), h = Math.max(1, Math.round(H * s));
    const cv = document.createElement('canvas'); cv.width = w; cv.height = h;
    const ctx = cv.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, w, h);
    const px = ctx.getImageData(0, 0, w, h).data;
    const nFaces = await faces(cv);
    if (img.close) img.close();
    return analyze(px, w, h, W, H, nFaces);
  }

  // SP-85: Fortschritt während der Server-Verarbeitung. Der Server meldet keine Zwischenstände (ein Aufruf); die
  // Schritte folgen deshalb der typischen Dauer der Pipeline (gemessen ~6 s mit isnet, KI 20–60 s) und sagen
  // ehrlich „läuft“ statt Prozent. Rückgabe {n, text}: n = Schrittnummer, damit die Seite nur bei Wechsel
  // neu schreibt (role=status liest jeden Wechsel vor – deshalb höchstens ~5 Ansagen, ≥ 2.5 s Abstand).
  const BUSY_STEPS = [
    [0, 'busy.1', 'Foto wird hochgeladen …'],
    [2500, 'busy.2', 'Gesicht wird gesucht und ausgerichtet …'],
    [5000, 'busy.3', 'Hintergrund wird freigestellt …'],
    [9000, 'busy.4', 'Belichtung und Weißabgleich werden angeglichen …'],
  ];
  function busyStep(ms, ai) {
    const steps = BUSY_STEPS.slice();
    if (ai) steps.push([14000, 'busy.ai', 'KI-Veredelung läuft – das dauert etwas länger …']);
    steps.push([ai ? 70000 : 25000, 'busy.slow', 'Dauert länger als üblich – bitte die Seite offen lassen …']);
    let n = 0;
    for (let i = 0; i < steps.length; i++) if (ms >= steps[i][0]) n = i;
    return { n, text: tr(steps[n][1], steps[n][2]) };
  }

  if (typeof window !== 'undefined') { window.precheck = precheck; window.precheckAnalyze = analyze; window.PRECHECK_THRESHOLDS = T; window.busyStep = busyStep; }
  if (typeof module !== 'undefined') module.exports = { analyze, T, busyStep };
})();
