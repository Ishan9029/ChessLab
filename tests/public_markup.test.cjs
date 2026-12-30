const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const app = { innerHTML: '', querySelectorAll: () => [] };
let copied;
const copy = {}; const elements = {'copy-pgn':copy};
const context = vm.createContext({
  assert, appElement: app, copyElement: copy,
  document: { getElementById: (id) => id === 'app' ? app : (elements[id] ||= {}) },
  window: {}, navigator: { clipboard: { writeText: (value) => { copied = value; } } },
  fetch: () => new Promise(() => {})
});
const code = fs.readFileSync('static/app.js', 'utf8');
vm.runInContext(code + `
const bad = '<img src=x onerror=alert(1)>';
assert.equal(escapeHTML(bad), '&lt;img src=x onerror=alert(1)&gt;');
assert.ok(!playerBar({players:{white:{name:bad}}},'white').includes(bad));
state.history = [{id:'test', white_name:bad, black_name:'Demo', result:'draw'}];
renderHistory();
assert.ok(!app.innerHTML.includes(bad));
state.replay = {white_name:bad, black_name:'Demo', pgn:bad};
renderReplay();
assert.ok(!app.innerHTML.includes(bad));
assert.equal(typeof copyElement.onclick, 'function');
copyElement.onclick();
`, context);
assert.equal(copied, '<img src=x onerror=alert(1)>');
console.log('HTML escaping, history, replay and lossless PGN copy passed.');
