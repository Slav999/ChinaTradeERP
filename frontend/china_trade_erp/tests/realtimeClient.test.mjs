import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
const {createRealtimeClient}=await import('data:text/javascript;base64,'+Buffer.from(await readFile(new URL('../src/utils/realtimeClient.js',import.meta.url))).toString('base64'))
const flush=()=>new Promise(resolve=>setImmediate(resolve))
function setup(authenticate=async()=>{}) {
  const sources=[],timers=new Map(),intervals=new Map(),statuses=[];let id=0,refreshes=0
  const client=createRealtimeClient({random:()=>0,authenticate,refresh:()=>refreshes++,status:value=>statuses.push(value),
    createSource(){const source={events:{},closed:false,addEventListener(name,fn){this.events[name]=fn},close(){this.closed=true}};sources.push(source);return source},
    setTimer(fn,ms){timers.set(++id,{fn,ms});return id},clearTimer:id=>timers.delete(id),
    setRepeating(fn,ms){intervals.set(++id,{fn,ms});return id},clearRepeating:id=>intervals.delete(id)})
  function run(ms){const entry=[...timers.entries()].find(([,item])=>item.ms===ms);assert.ok(entry,`timer ${ms}`);timers.delete(entry[0]);entry[1].fn()}
  return {client,sources,timers,intervals,statuses,run,get refreshes(){return refreshes}}
}
test('one source, event bursts coalesce, reconnect reconciles, and stop releases all timers',async()=>{
  const env=setup();env.client.start();await flush();assert.equal(env.sources.length,1)
  const first=env.sources[0];first.events.ready();assert.equal(env.client.isConnected(),true);assert.equal(env.refreshes,1)
  for(let i=0;i<20;i++)first.events.refresh()
  assert.equal([...env.timers.values()].filter(item=>item.ms===300).length,1)
  env.run(300);assert.equal(env.refreshes,2)
  first.onerror();assert.equal(first.closed,true);assert.equal(env.client.isConnected(),false)
  env.run(3000);await flush();assert.equal(env.sources.length,2)
  env.sources[1].events.ready();assert.equal(env.refreshes,3)
  first.events.ready();assert.equal(env.refreshes,3)
  assert.equal([...env.intervals.values()][0].ms,60000)
  env.client.stop();assert.equal(env.timers.size,0);assert.equal(env.intervals.size,0);assert.equal(env.sources[1].closed,true)
})
test('failed authentication retries with backoff and stale authentication cannot reopen a stopped session',async()=>{
  const env=setup(async()=>{throw Error('offline')});env.client.start();await flush()
  assert.equal(env.sources.length,0);env.run(3000);await flush();env.run(6000);await flush();assert.equal(env.client.isConnected(),false)
  env.client.stop();assert.equal(env.timers.size,0)
  let finish;const pending=setup(()=>new Promise(resolve=>finish=resolve));pending.client.start();pending.client.stop();finish();await flush();assert.equal(pending.sources.length,0)
})
test('unsupported or buffered streaming times out to fallback instead of disabling polling',async()=>{
  const env=setup();env.client.start();await flush();env.run(10000)
  assert.equal(env.client.isConnected(),false);assert.equal(env.sources[0].closed,true)
  env.client.stop()
})
