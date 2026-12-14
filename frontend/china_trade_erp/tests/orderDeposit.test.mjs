import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { randomUUID } from 'node:crypto';

const source = await readFile(new URL('../src/components/OrderDeposit.vue', import.meta.url), 'utf8');
const script = source.match(/<script>([\s\S]*?)<\/script>/)[1]
  .replace(/^import .*;\s*$/gm, '').replace('export default', 'return');

test('deposit submission waits for autosave, then uses the saved order', async () => {
  const calls = [];
  const api = { post: async (url, data) => { calls.push('deposit'); assert.equal(url, '/api/supplier-order/23/deposit/'); assert.equal(data.amount_cny, '300'); } };
  const component = new Function('axios', 'clearCacheByPrefix', 'askAction', 'crypto', script)(api, () => {}, () => true, { randomUUID });
  const context = {
    order: { id: 23 }, stage: 'full', amount: '300', pending: null,
    beforeApply: async () => { calls.push('save'); await Promise.resolve(); return {id:23}; },
    $emit: () => calls.push('refresh'), fail: error => { throw error; },
  };
  await component.methods.apply.call(context);
  assert.deepEqual(calls, ['save', 'deposit', 'refresh']);
  assert.equal(context.busy, false);
});

test('autosave failure prevents any deposit debit', async () => {
  let posted = false;
  const api = { post: async () => { posted = true; } };
  const component = new Function('axios', 'clearCacheByPrefix', 'askAction', 'crypto', script)(api, () => {}, () => true, { randomUUID });
  const context = {
    order: { id: 23 }, stage: 'full', amount: '300', pending: null,
    beforeApply: async () => undefined,
    fail(error) { this.error = error.message; },
  };
  await component.methods.apply.call(context);
  assert.equal(posted, false);
  assert.match(context.error, /Депозит не списан/);
  assert.equal(context.busy, false);
});
