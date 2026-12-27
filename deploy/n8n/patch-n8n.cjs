const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const assert = require('node:assert/strict');
const root = '/usr/local/lib/node_modules/n8n/node_modules/.pnpm';
const patches = [
  ['domutils', '2.8.0', '4.1.2'],
  ['domutils', '3.2.2', '4.1.2'],
  ['parse5', '7.3.0', '8.1.1'],
];
// Copy complete installed package trees, not altered metadata or ignored CVEs.
for (const [name, oldVersion, newVersion] of patches) {
  const parent = path.join(root, name + '@' + oldVersion, 'node_modules');
  const target = path.join(parent, name);
  const source = '/tmp/flowops-npm/' + name + '/node_modules';
  assert.equal(fs.realpathSync(target), target);
  const old = JSON.parse(fs.readFileSync(path.join(target, 'package.json'), 'utf8'));
  const replacement = JSON.parse(fs.readFileSync(path.join(source, name, 'package.json'), 'utf8'));
  assert.equal(old.name, name);
  assert.equal(old.version, oldVersion);
  assert.equal(replacement.name, name);
  assert.equal(replacement.version, newVersion);
  fs.rmSync(target, {recursive: true, force: false});
  fs.cpSync(path.join(source, name), target, {recursive: true, errorOnExist: true});
  const nested = path.join(target, 'node_modules');
  fs.mkdirSync(nested, {recursive: true});
  for (const entry of fs.readdirSync(source)) {
    if (entry === name || entry.startsWith('.')) continue;
    const dst = path.join(nested, entry);
    assert(!fs.existsSync(dst), 'unexpected overlapping package: ' + dst);
    fs.cpSync(path.join(source, entry), dst, {recursive: true, errorOnExist: true});
  }
  const api = createRequire(path.join(parent, 'flowops-probe.cjs'))(name);
  if (name === 'domutils') assert.equal(typeof api.getChildren, 'function');
  if (name === 'parse5') assert.equal(typeof api.parse('<p>flowops</p>'), 'object');
  console.log(name, oldVersion, '->', newVersion);
}
