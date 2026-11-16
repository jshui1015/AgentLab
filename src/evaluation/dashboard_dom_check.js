const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

function element() {
  return {
    value: '', textContent: '', children: [], dataset: {}, style: {}, events: {},
    append(...children) { this.children.push(...children); },
    appendChild(child) { this.append(child); },
    replaceChildren() { this.children = []; },
    insertRow() { const row = element(); this.append(row); return row; },
    insertCell() { return this.insertRow(); },
    addEventListener(type, handler) { this.events[type] = handler; },
  };
}

const html = fs.readFileSync(0, 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/);
assert.ok(script, 'The dashboard must include an inline script');
const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]);
const elements = new Map(ids.map(id => [id, element()]));
const get = id => {
  assert.ok(elements.has(id), 'Missing dashboard element: ' + id);
  return elements.get(id);
};
const context = vm.createContext({
  document: {getElementById: get, createElement: element},
  click(id) {
    const button = get(id);
    assert.equal(typeof button.events.click, 'function', id + ' has no click handler');
    button.events.click();
  },
});
vm.runInContext(script[1], context, {timeout: 1000});

const rows = () => get('room-summary').children.map(row => row.children.map(cell => String(cell.textContent)));
const bars = id => get(id).children.map(row => [row.children[0]?.textContent, row.children[2]?.textContent]);
const apply = date => {
  get('start-date').value = date;
  get('end-date').value = date;
  vm.runInContext("click('apply-filter')", context, {timeout: 1000});
};
apply('2026-11-16');
assert.deepEqual(rows(), [['alpha','2','150'],['beta','0','0'],['gamma','0','0']]);
assert.deepEqual(bars('booking-bars'), [['alpha','2'],['beta','0'],['gamma','0']]);
assert.deepEqual(bars('minute-bars'), [['alpha','150 min'],['beta','0 min'],['gamma','0 min']]);
assert.deepEqual(bars('day-bars'), [['2026-11-16','2']]);
assert.deepEqual(bars('hour-bars'), [['09:00','1'],['10:00','1']]);
assert.equal(String(get('cancellations').textContent), '0');
apply('2026-11-17');
assert.deepEqual(rows(), [['alpha','0','0'],['beta','1','120'],['gamma','0','0']]);
assert.deepEqual(bars('day-bars'), [['2026-11-17','1']]);
assert.deepEqual(bars('hour-bars'), [['13:00','1']]);
assert.equal(String(get('cancellations').textContent), '1');
vm.runInContext("click('reset-filter')", context, {timeout: 1000});
assert.deepEqual(rows(), [['alpha','2','150'],['beta','1','120'],['gamma','0','0']]);
assert.deepEqual(bars('minute-bars'), [['alpha','150 min'],['beta','120 min'],['gamma','0 min']]);
assert.equal(String(get('cancellations').textContent), '1');
assert.equal(get('start-date').value, '');
assert.equal(get('end-date').value, '');
console.log('Apply and Reset updated charts, room summary and cancellation counts.');
