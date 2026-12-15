// Führt backCameras()/pickLens() aus static/livecam.js mit node aus (Objektivwahl, v1.9.0).
// Eingabe: JSON-Liste [{devices, saved}] auf stdin, Ausgabe: JSON-Liste der gewählten deviceIds.
const { backCameras, pickLens } = require(process.argv[2]);
let raw = '';
process.stdin.on('data', (c) => { raw += c; });
process.stdin.on('end', () => {
  const cases = JSON.parse(raw);
  process.stdout.write(JSON.stringify(cases.map(c => pickLens(backCameras(c.devices), c.saved || ''))));
});
