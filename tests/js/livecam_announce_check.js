// SP-72: announceStep() aus static/livecam.js mit node ausführen. Eingabe: JSON-Liste [[text, ms], …] (eine Folge),
// Ausgabe: JSON-Liste der Ansagen (Text oder null) je Schritt.
const { announceStep, newAnnouncer } = require(process.argv[2]);
let raw = '';
process.stdin.on('data', (c) => { raw += c; });
process.stdin.on('end', () => {
  const st = newAnnouncer();
  process.stdout.write(JSON.stringify(JSON.parse(raw).map(([t, ms]) => announceStep(st, t, ms))));
});
