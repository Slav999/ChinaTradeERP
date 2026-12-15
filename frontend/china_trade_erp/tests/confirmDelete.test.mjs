import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { shallowRef } from 'vue';

const source = (await readFile(new URL('../src/utils/confirmDelete.js', import.meta.url), 'utf8'))
  .replace(/^import .*;\s*$/gm, '').replace(/export /g, '');
function service() {
  return new Function('shallowRef', source + '\nreturn {chooseExit, askReason, confirmDelete, settleDeletion, deletionRequest};')(shallowRef);
}
test('deletion waits for explicit approval and clears the request', async () => {
  const s = service();
  let settled = false;
  const pending = s.confirmDelete('Delete order?').then(result => { settled = true; return result; });
  await Promise.resolve();
  assert.equal(settled, false);
  assert.equal(s.deletionRequest.value.message, 'Delete order?');
  s.settleDeletion(true);
  assert.equal(await pending, true);
  assert.equal(s.deletionRequest.value, null);
});
test('cancel and dismissal never approve deletion', async () => {
  const s = service();
  for (const answer of [false, undefined, 'true']) {
    const pending = s.confirmDelete('Delete?');
    s.settleDeletion(answer);
    assert.equal(await pending, false);
  }
});
test('double click does not enqueue another destructive operation', async () => {
  const s = service();
  const first = s.confirmDelete('First');
  assert.equal(await s.confirmDelete('Second'), false);
  assert.equal(s.deletionRequest.value.message, 'First');
  s.settleDeletion(true);
  assert.equal(await first, true);
  s.settleDeletion();
  const next = s.confirmDelete('Next');
  s.settleDeletion(false);
  assert.equal(await next, false);
});

test('exit requires a specific choice and cancelling text input returns null', async () => {
  const s = service()
  for (const value of ['save', 'discard', false]) {
    const pending = s.chooseExit()
    s.settleDeletion(value)
    assert.equal(await pending, value)
  }
  const reason = s.askReason('Reason')
  s.settleDeletion(false)
  assert.equal(await reason,null)
})
