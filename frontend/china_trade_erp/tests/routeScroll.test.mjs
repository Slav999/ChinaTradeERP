import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';

const source=await readFile(new URL('../src/utils/routeScroll.js',import.meta.url),'utf8');
const {routeScrollPosition}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));

test('customer, supplier and samples cards always open at the top, including history navigation',()=>{
  for(const section of ['customer-orders','supplier-orders','samples-trips']) {
    for(const id of ['15','16','new']) {
      assert.deepEqual(routeScrollPosition({path:`/${section}/${id}`},{path:`/${section}/14`},{left:20,top:900}),{left:0,top:0});
    }
  }
});

test('same-card query changes do not reset reading position',()=>{
  assert.equal(routeScrollPosition({path:'/supplier-orders/15',query:{tab:'files'}},{path:'/supplier-orders/15',query:{}},null),false);
});

test('browser back to a list restores its saved position and other pages start at top',()=>{
  assert.deepEqual(routeScrollPosition({path:'/customer-orders'},{path:'/customer-orders/15'},{left:0,top:500}),{left:0,top:500});
  assert.deepEqual(routeScrollPosition({path:'/products'},{path:'/warehouse'},null),{left:0,top:0});
});
