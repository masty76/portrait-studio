// Führt analyze() aus static/precheck.js mit node aus (SP-21). Aufruf:
//   node precheck_check.js <precheck.js> <rgba.raw> <w> <h> <W> <H>
// Ausgabe: JSON {hints, info} auf stdout.
const fs = require('fs');
const [, , lib, raw, w, h, W, H] = process.argv;
const { analyze } = require(lib);
const px = new Uint8ClampedArray(fs.readFileSync(raw));
process.stdout.write(JSON.stringify(analyze(px, +w, +h, +W, +H, null)));
