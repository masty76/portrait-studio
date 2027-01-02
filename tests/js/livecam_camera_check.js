// SP-92/SP-94: reine Funktionen aus static/livecam.js mit node. Eingabe: {problems:[[name,msg]], places:[[ua,touch]],
// tilt:[[size,ms]], sizes:[[box,h]]}; Ausgabe: gleiche Schlüssel mit den Ergebnissen.
const m = require(process.argv[2]);
let raw = '';
process.stdin.on('data', (c) => { raw += c; });
process.stdin.on('end', () => {
  const j = JSON.parse(raw), st = m.newTilt();
  process.stdout.write(JSON.stringify({
    problems: (j.problems || []).map(([n, t]) => m.cameraProblem(n, t)),
    places: (j.places || []).map(([u, t]) => m.permissionPlace(u, t)),
    tilt: (j.tilt || []).map(([s, ms]) => m.tiltStep(st, s, ms)),
    sizes: (j.sizes || []).map(([b, h]) => m.sizeOf(b, h)),
    texts: ['denied', 'system', 'dismissed', 'busy', 'missing', 'other'].flatMap(
      k => ['ios', 'ios_app', 'android', 'desktop'].map(p => m.problemText(k, p, 'TestError'))),
  }));
});
