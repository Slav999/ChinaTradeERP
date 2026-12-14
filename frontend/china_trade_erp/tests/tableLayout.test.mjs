import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

const source = await readFile(new URL('../src/utils/tableLayout.js', import.meta.url), 'utf8');
const { normalizeLayout, visibleColumns, moveColumn, shiftVisibleColumn } = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const definitions = [{key:'number'}, {key:'supplier'}, {key:'status'}, {key:'price',available:false}, {key:'track',defaultVisible:false}];
const keys = columns => columns.map(column => column.key);

test('default columns stay in their original order and optional columns start hidden', () => {
  assert.deepEqual(keys(visibleColumns(definitions, normalizeLayout(definitions))), ['number','supplier','status']);
});
test('saved order aligns headers and rows and respects permissions', () => {
  const layout = normalizeLayout(definitions, {order:['status','number','track','price'],hidden:['supplier']});
  assert.deepEqual(keys(visibleColumns(definitions, layout)), ['status','number','track']);
  assert.deepEqual(keys(visibleColumns(definitions, layout, false)), ['number','supplier','status']);
});
test('new columns and stale saved keys are reconciled safely', () => {
  const layout = normalizeLayout(definitions, {order:['removed','status','status'],hidden:['removed']});
  assert.deepEqual(layout.order, ['status','number','supplier','price','track']);
  assert.deepEqual(layout.hidden, ['track']);
});
test('dragging moves the entire column without mutating the prior layout', () => {
  const original = normalizeLayout(definitions);
  assert.deepEqual(moveColumn(original,'status','number').order, ['status','number','supplier','price','track']);
  assert.deepEqual(moveColumn(original,'number','status').order, ['supplier','status','number','price','track']);
  assert.equal(original.order[0],'number');
  assert.equal(moveColumn(original,'missing','status'),original);
});
test('at least one authorized column remains visible', () => {
  const layout = normalizeLayout(definitions, {order:['number'],hidden:['number','supplier','status','track']});
  assert.deepEqual(keys(visibleColumns(definitions, layout)), ['number']);
});


test('actions stay visible at the right edge even with an older saved layout', () => {
  const columns = [...definitions, {key:'actions'}];
  const saved = {order:['actions','status','number','track'],hidden:['actions','supplier']};
  const layout = normalizeLayout(columns,saved);
  assert.equal(layout.order.at(-1),'actions');
  assert.equal(layout.hidden.includes('actions'),false);
  assert.deepEqual(keys(visibleColumns(columns,layout)),['status','number','track','actions']);
  assert.equal(keys(visibleColumns(columns,layout,false)).at(-1),'actions');
  assert.equal(moveColumn(layout,'actions','number'),layout);
  assert.equal(moveColumn(layout,'number','actions'),layout);
  assert.equal(moveColumn(layout,'number','status').order.at(-1),'actions');
});


test('one arrow click swaps visible neighbors, skips hidden and forbidden columns, and keeps actions last', () => {
  const columns=[...definitions,{key:'actions'}];
  const layout=normalizeLayout(columns,{order:['number','supplier','price','status','track','actions'],hidden:['supplier','track']});
  const moved=shiftVisibleColumn(columns,layout,'number',1);
  assert.deepEqual(keys(visibleColumns(columns,moved)),['status','number','actions']);
  assert.equal(moved.order.at(-1),'actions');
  assert.deepEqual(moved.hidden,layout.hidden);
  assert.deepEqual(shiftVisibleColumn(columns,moved,'number',-1),layout);
  assert.equal(shiftVisibleColumn(columns,layout,'number',-1),layout);
  assert.equal(shiftVisibleColumn(columns,layout,'status',1),layout);
  assert.equal(shiftVisibleColumn(columns,layout,'actions',-1),layout);
});
