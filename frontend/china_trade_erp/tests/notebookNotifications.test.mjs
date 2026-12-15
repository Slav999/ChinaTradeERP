import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

const source = await readFile(new URL('../src/components/NotificationCenter.vue',import.meta.url),'utf8');
const script = source.match(/<script>([\s\S]*?)<\/script>/)[1].replace(/^import .*\s*$/gm,'').replace('export default','return');
const component = new Function('axios','AUTH_SESSION_KEY','playNotificationSound','accessState',script)({},'auth',()=>{},{});

test('opening a reminder reads it and opens its notebook entry without changing ERP route', async () => {
  const target = new EventTarget(), events = [];
  globalThis.window = target;
  target.addEventListener('open-personal-note',event=>events.push(event.detail));
  const calls = [];
  const context = {isOpen:true,markRead:async item=>calls.push(item.key),removeToast:key=>calls.push(key),
    $router:{push:()=>assert.fail('A note reminder must not navigate to warehouse')}};
  const item = {key:'note_reminder:1',kind:'note_reminder',payload:{note_id:7,company_id:2}};
  await component.methods.openNotification.call(context,item);
  assert.equal(context.isOpen,false);
  assert.deepEqual(events,[{note_id:7,company_id:2}]);
  assert.deepEqual(calls,['note_reminder:1','note_reminder:1']);
});

test('ordinary ERP notifications keep their existing navigation', async () => {
  const routes = [];
  const context = {isOpen:true,markRead:async()=>{},removeToast:()=>{},$route:{path:'/profile'},$router:{push:async route=>routes.push(route)}};
  await component.methods.openNotification.call(context,{kind:'payment_receipt',key:'payment:1',action:{path:'/supplier-orders/23'}});
  assert.deepEqual(routes,[{path:'/supplier-orders/23'}]);
});
