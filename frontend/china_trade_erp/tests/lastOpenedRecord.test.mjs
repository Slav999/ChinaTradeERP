import assert from 'node:assert/strict';
import test from 'node:test';
import {readFile} from 'node:fs/promises';
import {reactive,computed,watch,effectScope,nextTick} from 'vue';

const source=(await readFile(new URL('../src/composables/useLastOpenedRecord.js',import.meta.url),'utf8'))
  .replace(/^import .*;\s*$/gm,'').replaceAll('export function','function');
function environment(storage=new Map()) {
  const accessState=reactive({user:{id:1,company_id:2}});
  const api=new Function('reactive','computed','watch','accessState','sessionStorage',source+'\nreturn {rememberOpenedRecord,useLastOpenedRecord};')(
    reactive,computed,watch,accessState,{getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value)});
  const scope=effectScope();
  return {...api,accessState,storage,scope,view:section=>scope.run(()=>api.useLastOpenedRecord(section))};
}

test('only the last record is marked, independently per list',()=>{
  const env=environment(),buyers=env.view('customer-orders'),suppliers=env.view('supplier-orders'),samples=env.view('samples-trips');
  env.rememberOpenedRecord('customer-orders',15);
  assert.equal(buyers.isLastOpened(15),true);assert.equal(suppliers.isLastOpened(15),false);
  buyers.markOpened(16);assert.equal(buyers.isLastOpened(15),false);assert.equal(buyers.isLastOpened('16'),true);
  samples.markOpened(29);assert.equal(samples.isLastOpened(29),true);assert.equal(suppliers.isLastOpened(29),false);
  env.scope.stop();
});

test('the marker survives remount and reload within the browser session',()=>{
  const storage=new Map(),first=environment(storage);
  first.view('products').markOpened(42);first.scope.stop();
  const second=environment(storage);
  assert.equal(second.view('products').isLastOpened(42),true);
  second.scope.stop();
});

test('companies and users do not inherit each other’s marker',async()=>{
  const env=environment(),view=env.view('warehouse');view.markOpened(1);
  env.accessState.user.company_id=3;await nextTick();assert.equal(view.isLastOpened(1),false);view.markOpened(2);
  env.accessState.user.company_id=2;await nextTick();assert.equal(view.isLastOpened(1),true);
  env.accessState.user.id=4;await nextTick();assert.equal(view.isLastOpened(1),false);
  env.scope.stop();
});

test('dynamic supplier/sample scope changes and new orders are handled safely',async()=>{
  const env=environment(),route=reactive({samples:false}),view=env.view(()=>route.samples?'samples-trips':'supplier-orders');
  view.markOpened(27);route.samples=true;await nextTick();assert.equal(view.isLastOpened(27),false);
  view.markOpened(29);route.samples=false;await nextTick();assert.equal(view.isLastOpened(27),true);
  view.markOpened('new');assert.equal(view.isLastOpened(27),true);
  env.scope.stop();
});
