// Führt app.js mit einem Mini-DOM aus und gibt je Rolle die sichtbaren Menüpunkte als JSON aus.
// Aufruf: node nav_check.js <pfad/app.js>. Kein npm-Paket nötig.
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
function mkNode(tag) {
  return { tag, kids: [], classList: { add() {}, toggle() {}, remove() {}, contains() { return false; } },
    append(...k) { this.kids.push(...k); }, prepend(...k) { this.kids.unshift(...k); }, querySelector() { return null; },
    insertBefore() {}, setAttribute() {}, contains() { return false; } };
}
async function run(role) {
  const body = mkNode('body');
  const ctx = { document: { createElement: mkNode, createElementNS: (ns, t) => mkNode(t), body, addEventListener() {},
    documentElement: mkNode('html'), querySelector: () => null },
    location: {}, console,
    fetch: async (url) => ({ status: 200, ok: true,
      json: async () => url === '/api/me' ? { role, username: 'x', totp_enabled: true } : { pending: 0 } }) };
  vm.createContext(ctx);
  vm.runInContext(src + '\n;globalThis.__nav = nav;', ctx);
  await ctx.__nav('index.html');
  const links = [];
  (function walk(n) { if (n && n.tag === 'a' && n.id) links.push(n.id); (n && n.kids || []).forEach(walk); })(body);
  return links;
}
(async () => {
  const out = {};
  for (const r of ['admin', 'editor', 'viewer']) out[r] = await run(r);
  console.log(JSON.stringify(out));
})();
