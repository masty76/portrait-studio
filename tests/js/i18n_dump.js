// SP-58b: i18n.js mit node laden und Wörterbuch + Spracherkennung als JSON ausgeben.
// Eingabe (stdin): JSON-Liste von Fällen [stored, [browser…]] für detect().
const m = require(process.argv[2]);
let raw = '';
process.stdin.on('data', (c) => { raw += c; });
process.stdin.on('end', () => {
  const cases = JSON.parse(raw || '[]');
  process.stdout.write(JSON.stringify({ langs: m.LANGS, dict: m.DICT, detect: cases.map(([s, b]) => m.detect(s, b)),
                                         fill: m.fill('a {x} b {y}', { x: '<i>' }) }));
});
