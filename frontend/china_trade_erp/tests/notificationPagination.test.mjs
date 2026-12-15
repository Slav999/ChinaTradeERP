import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';

const source=await readFile(new URL('../src/components/NotificationCenter.vue',import.meta.url),'utf8');
const script=source.match(/<script>([\s\S]*?)<\/script>/)[1].replace(/^import .*\s*$/gm,'').replace('export default','return');

test('older notification pages preserve full unread count and do not make sound or toasts',async()=>{
  globalThis.localStorage={getItem:()=> '1'};
  const requests=[], sounds=[], toasts=[];
  const recent={key:'new:1',is_read:false};
  const old={key:'old:2',is_read:false};
  const api={get:async(url,{params})=>{requests.push(params);return {data:params.offset?{results:[old],has_more:false,next_offset:51}:{results:[recent],unread_count:70,has_more:true,next_offset:50}};}};
  const component=new Function('axios','AUTH_SESSION_KEY','playNotificationSound','accessState',script)(api,'auth',(...args)=>sounds.push(args),{user:{id:1,company_id:2}});
  const ctx={...component.data(),soundScope:'1:2',knownSoundKeys:new Set(['new:1']),showNewToasts:items=>toasts.push(...items)};
  ctx.fetchNotifications=component.methods.fetchNotifications.bind(ctx);
  await ctx.fetchNotifications();await component.methods.loadMore.call(ctx);
  assert.equal(ctx.items.length,2);assert.equal(ctx.unreadCount,70);assert.equal(ctx.hasMore,false);
  assert.equal(requests.at(-1).offset,50);assert.deepEqual(sounds,[]);assert.ok(toasts.every(item=>item.key==='new:1'));
});


test('unread filter resets pagination and asks the server to filter every page',async()=>{
  globalThis.localStorage={getItem:()=> '1'};
  const requests=[];
  const api={get:async(url,{params})=>{requests.push(params);return {data:{results:[],unread_count:4,has_more:true,next_offset:50}}}};
  const component=new Function('axios','AUTH_SESSION_KEY','playNotificationSound','accessState',script)(api,'auth',()=>{},{user:{id:1,company_id:2}});
  const ctx={...component.data(),loadedPages:3,showNewToasts:()=>{}};
  ctx.fetchNotifications=component.methods.fetchNotifications.bind(ctx);
  await component.methods.setFilter.call(ctx,'unread');
  assert.equal(ctx.loadedPages,1);
  assert.equal(ctx.isLoading,false);
  assert.equal(ctx.unreadCount,4);
  assert.deepEqual(requests,[{limit:50,unread_only:true}]);
  await component.methods.loadMore.call(ctx);
  assert.ok(requests.every(params=>params.unread_only));
  assert.equal(requests.at(-1).offset,50);
  await component.methods.setFilter.call(ctx,'all');
  assert.equal(requests.at(-1).unread_only,false);
  assert.equal(ctx.loadedPages,1);
});


test('teleported notification panel stays open for its own controls and closes outside',()=>{
  const component=new Function('axios','AUTH_SESSION_KEY','playNotificationSound','accessState',script)({},'auth',()=>{},{user:{id:1,company_id:2}});
  const inside={}, outside={};
  const ctx={isOpen:true,$refs:{root:{contains:()=>false},panel:{contains:target=>target===inside}}};
  component.methods.handleOutsideClick.call(ctx,{target:inside});
  assert.equal(ctx.isOpen,true);
  component.methods.handleOutsideClick.call(ctx,{target:outside});
  assert.equal(ctx.isOpen,false);
});


test('background polling continues with sound and a single timer, including after tab switches',async()=>{
  globalThis.localStorage={getItem:()=> '1'};
  const document={hidden:true,addEventListener(){},removeEventListener(){}};
  let requests=0,sounds=0;
  const timers=new Map();
  const window={setInterval(fn,ms){assert.equal(ms,30000);timers.set(1,fn);return 1},clearInterval(id){timers.delete(id)},clearTimeout(){},addEventListener(){},removeEventListener(){}};
  const api={get:async()=>{requests++;return {data:{results:[{key:'event:'+requests,is_read:false}],unread_count:1}}}};
  const component=new Function('axios','AUTH_SESSION_KEY','playNotificationSound','accessState','document','window',script)(api,'auth',()=>{sounds++},{user:{id:1,company_id:2}},document,window);
  const ctx={...component.data(),soundScope:'1:2',showNewToasts(){},updateToastTop(){},$refs:{root:{closest:()=>null}}};
  for(const [name,fn] of Object.entries(component.methods))if(!['showNewToasts','updateToastTop'].includes(name))ctx[name]=fn.bind(ctx);
  component.mounted.call(ctx);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(requests,1);assert.equal(sounds,1);assert.equal(timers.size,1);
  await timers.get(1)();
  assert.equal(requests,2);assert.equal(sounds,2);
  ctx.handleVisibilityChange();assert.equal(requests,2);
  document.hidden=false;ctx.handleVisibilityChange();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(requests,3);assert.equal(timers.size,1);
  component.beforeUnmount.call(ctx);
  assert.equal(timers.size,0);
  await ctx.fetchNotifications();assert.equal(requests,3);
});

test('background request finishes normally without starting concurrent requests',async()=>{
  globalThis.localStorage={getItem:()=> '1'};
  const document={hidden:true};let complete,requests=0,toasts=0;
  const api={get:()=>{requests++;return new Promise(resolve=>{complete=resolve})}};
  const component=new Function('axios','AUTH_SESSION_KEY','playNotificationSound','accessState','document',script)(api,'auth',()=>{},{user:{id:1,company_id:2}},document);
  const ctx={...component.data(),showNewToasts(){toasts++}};
  ctx.fetchNotifications=component.methods.fetchNotifications.bind(ctx);
  const pending=ctx.fetchNotifications();
  await ctx.fetchNotifications();assert.equal(requests,1);
  complete({data:{results:[],has_more:false}});
  await pending;
  assert.equal(toasts,1);assert.equal(ctx.fetching,false);
});


test('healthy SSE suppresses timer polling and unrelated chat events do not reload notifications',()=>{
  const component=new Function('axios','AUTH_SESSION_KEY','playNotificationSound','accessState',script)({},'auth',()=>{},{user:{id:1,company_id:2}});
  let requests=0;const ctx={...component.data(),fetchNotifications(){requests++}};
  component.methods.handleRealtimeStatus.call(ctx,{detail:{connected:true}});
  component.methods.pollNotifications.call(ctx);assert.equal(requests,0);
  component.methods.handleRealtimeRefresh.call(ctx,{detail:{topics:['chat']}});assert.equal(requests,0);
  component.methods.handleRealtimeRefresh.call(ctx,{detail:{topics:['notifications']}});assert.equal(requests,1);
  component.methods.handleRealtimeStatus.call(ctx,{detail:{connected:false}});
  component.methods.pollNotifications.call(ctx);assert.equal(requests,2);
});
