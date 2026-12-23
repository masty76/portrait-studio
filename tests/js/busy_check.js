// SP-85: busyStep() aus static/precheck.js mit node ausführen. Eingabe: JSON-Liste [[ms, ai], …],
// Ausgabe: JSON-Liste der Ergebnisse {n, text}.
const { busyStep } = require(process.argv[2]);
let raw = '';
process.stdin.on('data', (c) => { raw += c; });
process.stdin.on('end', () => {
  process.stdout.write(JSON.stringify(JSON.parse(raw).map(([ms, ai]) => busyStep(ms, ai))));
});
