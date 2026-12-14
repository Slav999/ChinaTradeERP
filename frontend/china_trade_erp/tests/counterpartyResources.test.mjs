import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { File } from 'node:buffer';
import test from 'node:test';
import axios from 'axios';

// Exercise the component's upload method through Axios's real request transforms.
// Backend multipart tests alone cannot detect accidental JSON serialization here.
const source = await readFile(new URL('../src/components/CounterpartyResources.vue', import.meta.url), 'utf8');
const script = source.match(/<script>([\s\S]*?)<\/script>/)[1]
  .replace(/^import .*;\s*$/gm, '').replace('export default', 'return').replace('components: { DepositOffsets },', 'components: {},');

test('documents remain multipart despite the shared JSON default, one request per file', async () => {
  const requests = [];
  const api = axios.create({
    headers: { 'Content-Type': 'application/json' },
    adapter: async config => {
      assert.ok(config.data instanceof FormData, 'Document must not be serialized as JSON');
      assert.match(config.headers.get('Content-Type'), /^multipart\/form-data/);
      requests.push(config.data);
      return { status: 201, data: {}, headers: {}, config };
    },
  });
  const component = new Function('axios', 'hasPermission', 'accessState', script)(api, () => true, {});
  const context = {
    base: '/api/counterparties/1/',
    $emit: () => {},
    load: async () => {}, fail: error => { throw error; },
  };
  const event = { target: { value: 'selected', files: [
    new File(['price'], 'price.xlsx'), new File(['catalog'], 'catalog.pdf'),
  ] } };
  await component.methods.upload.call(context, event);
  assert.equal(requests.length, 2);
  assert.deepEqual(requests.map(data => data.get('file').name), ['price.xlsx', 'catalog.pdf']);
  assert.ok(requests.every(data => data.getAll('file').length === 1));
  assert.ok(requests.every(data => !data.has('qr_code_image')));
  assert.ok(requests.every(data => !data.has('title') && !data.has('comment')));
  assert.equal(context.busy, false);
  assert.equal(context.error, '');
});

test('customer cards load their deposit with sales permissions', async () => {
  const paths = [];
  const api = { get: async path => { paths.push(path); return { data: path.endsWith('deposit/') ? { balance: '500', currency_code: 'RUB', entries: [] } : [] }; } };
  const component = new Function('axios', 'hasPermission', 'accessState', script)(api, permission => permission === 'pricing.sale.view', { user: {} });
  const context = { base: '/api/counterparties/2/', isSupplier: false, fail: error => { throw error; } };
  context.canViewDeposit = component.computed.canViewDeposit.call(context);
  assert.equal(context.canViewDeposit, true);
  await component.methods.load.call(context);
  assert.deepEqual(paths, ['/api/counterparties/2/documents/', '/api/counterparties/2/deposit/']);
  assert.equal(context.deposit.balance, '500');
  assert.equal(context.deposit.currency_code, 'RUB');
});

function depositContext(component, adjustment='2000',reason='') {
  const context={adjustment,reason,busy:false,depositError:'',$refs:{},$nextTick:fn=>fn(),$emit:()=>{},base:'/api/counterparties/1/',account:'customer'};
  Object.defineProperty(context,'hasPendingDeposit',{get:()=>String(context.adjustment).trim()!=='' || context.reason.trim()!==''});
  for(const [name,method] of Object.entries(component.methods)) context[name]=method.bind(context);
  return context;
}

test('missing deposit reason blocks both saving and closing without posting',async()=>{
  const component=new Function('axios','hasPermission','accessState',script)({post:()=>assert.fail('Incomplete deposit must not be submitted')},()=>true,{});
  const context=depositContext(component);
  assert.equal(await context.savePendingDeposit(),false);
  assert.equal(context.canClose(),false);
  assert.equal(context.depositError,'Enter a reason for the deposit.');
  assert.equal(context.adjustment,'2000');
});

test('saving the card also saves a complete pending deposit and clears its draft',async()=>{
  const calls=[];
  const component=new Function('axios','hasPermission','accessState',script)({post:async(url,data)=>{calls.push(data);return {data:{balance:'2000'}};}},()=>true,{});
  const context=depositContext(component,'2000','Opening balance');
  assert.equal(context.canClose(),false);
  assert.equal(await context.savePendingDeposit(),true);
  assert.equal(calls.length,1);assert.equal(calls[0].amount,'2000');
  assert.equal(context.canClose(),true);assert.equal(context.adjustment,'');assert.equal(context.reason,'');
});
