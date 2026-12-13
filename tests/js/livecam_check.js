// Führt framingHints() aus static/livecam.js mit node aus (SP-09). Eingabe: JSON-Liste von Fällen auf stdin
// [{box|null, w, h, mirrored}], Ausgabe: JSON-Liste der Hinweislisten.
const { framingHints } = require(process.argv[2]);
let raw = '';
process.stdin.on('data', (c) => { raw += c; });
process.stdin.on('end', () => {
  const cases = JSON.parse(raw);
  process.stdout.write(JSON.stringify(cases.map(c => framingHints(c.box, c.w, c.h, c.mirrored))));
});
