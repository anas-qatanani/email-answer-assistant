// node --test. The page's own rule on the recorded emails must give the totals the page shows.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const read = (f) => readFileSync(new URL(`../${f}`, import.meta.url), 'utf8');
const window = {};
vm.runInNewContext(read('runs.js'), { window });
const app = read('app.js'), route = vm.runInNewContext(`const MIN_MATCH=${/MIN_MATCH=([.\d]+)/.exec(app)[1]};${app.slice(0, app.indexOf('\n}') + 2)};route`);

test('each threshold gives the recorded totals', () => {
  assert.equal(window.RUNS.runs.length, window.RUNS.score.emails);
  for (const [bar, want] of Object.entries(window.RUNS.score.bars)) {
    const n = { draft: 0, person: 0, order: 0, skip: 0 };
    for (const x of window.RUNS.runs) n[route(x.result, Number(bar))[0]]++;
    assert.deepEqual(n, { draft: want.action_draft, person: want.action_person, order: want.action_order, skip: want.action_skip }, `threshold ${bar}`);
  }
});
test('when in doubt a person answers', () => {
  const good = { sort: { kind: 'question', confidence: 0.9, wants_person: 0 }, hits: [{ score: 0.8 }], draft: { found: true, grounded: 0.9 } };
  const say = (change) => route({ ...good, ...change }, 0.7)[0], sort = (s) => ({ sort: { ...good.sort, ...s } });
  assert.equal(say({}), 'draft');
  for (const change of [sort({ confidence: 0.69 }), sort({ wants_person: 0.5 }), sort({ kind: 'complaint' }), { hits: [] }, { hits: [{ score: 0.39 }] },
    { draft: { found: false, grounded: 1 } }, { draft: { found: true, grounded: 0.49 } }, { draft: { found: true } }, { draft: undefined }]) assert.equal(say(change), 'person', JSON.stringify(change));
  for (const change of [sort({ confidence: 0.7 }), sort({ wants_person: 0.49 }), sort({ wants_person: undefined }), { hits: [{ score: 0.4 }] }, { draft: { found: true, grounded: 0.5 } }]) assert.equal(say(change), 'draft', JSON.stringify(change));
  assert.deepEqual([say(sort({ kind: 'order' })), say(sort({ kind: 'other' })), say(sort({ kind: 'other', confidence: 0.1 }))], ['order', 'skip', 'person']);
});
