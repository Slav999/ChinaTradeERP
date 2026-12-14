import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import test from 'node:test';
import * as Vue from 'vue';
import {parse} from '@vue/compiler-sfc';
import {compile} from '@vue/compiler-dom';
import {renderToString} from '@vue/server-renderer';

const source = await readFile(new URL('../src/components/CustomerOrderPayments.vue', import.meta.url),'utf8');
const script = source.match(/<script>([\s\S]*?)<\/script>/)[1].replace(/^import .*;\s*$/gm,'').replace('export default','return');
function setup(api, beforeRecord=async()=>true) {
  const component=new Function('axios','clearCacheByPrefix','crypto',script)(api,()=>{},{randomUUID});
  const ctx={...component.data(),orderId:23,beforeRecord,$emit:()=>{},disabled:false};
  for(const [name,method] of Object.entries(component.methods)) ctx[name]=method.bind(ctx);
  ctx.mode='payment';ctx.method='cash';ctx.amount='100';
  return ctx;
}

test('customer settlement waits for successful autosave before posting payment',async()=>{
  const calls=[];
  const ctx=setup({post:async(url,form)=>{calls.push('payment');assert.equal(form.get('method'),'cash');assert.equal(form.get('amount'),'100');return {data:{summary:{paid:'100'},operations:[]}};}},async()=>{calls.push('save');return true;});
  await ctx.submit();
  assert.deepEqual(calls,['save','payment']);assert.equal(ctx.summary.paid,'100');assert.equal(ctx.mode,'');assert.equal(ctx.busy,false);
});

test('failed order save prevents any money operation',async()=>{
  const ctx=setup({post:()=>assert.fail('Must not record payment')},async()=>false);
  await ctx.submit();assert.equal(ctx.error,'Unable to save order.');assert.equal(ctx.mode,'payment');assert.equal(ctx.busy,false);
});

test('lost response can be retried with the same idempotency key',async()=>{
  const keys=[];
  const ctx=setup({post:async(url,form)=>{keys.push(form.get('request_id'));if(keys.length===1)throw Error('offline');return {data:{summary:{paid:'100'},operations:[]}};}});
  await ctx.submit();assert.equal(ctx.mode,'payment');
  await ctx.submit();assert.equal(keys.length,2);assert.equal(keys[0],keys[1]);
});

test('an old summary request cannot overwrite a newer payment balance',async()=>{
  const resolves=[];
  const ctx=setup({get:()=>new Promise(resolve=>resolves.push(resolve))});
  const first=ctx.load(),second=ctx.load();
  resolves[1]({data:{summary:{paid:'300'},operations:[]}});await second;
  resolves[0]({data:{summary:{paid:'0'},operations:[]}});await first;
  assert.equal(ctx.summary.paid,'300');assert.equal(ctx.loading,false);
});

test('clicks inside the teleported payment panel keep it open',()=>{
  const ctx=setup({});ctx.open=true;
  const inside={};
  ctx.$refs={root:{contains:()=>false},panel:{contains:target=>target===inside}};
  ctx.outside({target:inside});assert.equal(ctx.open,true);
  ctx.outside({target:{}});assert.equal(ctx.open,false);
});

test('reversal form renders within the selected operation instead of above history',async()=>{
  const component=new Function('axios','clearCacheByPrefix','crypto',script)({},()=>{},{randomUUID});
  const {code}=compile(parse(source).descriptor.template.content,{mode:'function',prefixIdentifiers:true});
  component.render=new Function('Vue',code)(Vue);
  component.watch={};
  const initial=component.data();
  component.data=()=>({...initial,open:true,mode:'reverse',original:2,summary:{total:'500',paid:'200',balance:'300',status:'partial'},operations:[
    {id:1,kind:'payment',method:'cash',amount:'100',payment_date:'2026-11-24'},
    {id:2,kind:'deposit',method:'deposit',amount:'100',payment_date:'2026-11-24'},
  ]});
  const app=Vue.createSSRApp(component,{orderId:23,canManage:true,beforeRecord:async()=>true});
  app.component('HelpHint',{props:['caption','content'],render(){return Vue.h('button', {type:'button', title:this.content}, '?')}});
  app.config.globalProperties.$t=value=>value;
  const context={};await renderToString(app,context);
  const html=context.teleports.body;
  assert.equal((html.match(/<form/g)||[]).length,1);
  assert.ok(html.indexOf('<form')>html.indexOf('data-operation-id="2"'));
  assert.ok(html.includes('Reason'));
});

test('declining automatic credit reverses that allocation with an explicit reason',async()=>{
  let posted;
  const ctx=setup({post:async(url,form)=>{posted=form;return {data:{summary:{paid:'600'},operations:[]}};}});
  ctx.$t=value=>value;
  await ctx.undoAutoCredit({id:8});
  assert.equal(posted.get('action'),'reverse');
  assert.equal(posted.get('original_id'),'8');
  assert.equal(posted.get('comment'),'Do not credit to deposit');
});

test('compensation form offers deposit credit and explains the effect on order value',async()=>{
  const component=new Function('axios','clearCacheByPrefix','crypto',script)({},()=>{},{randomUUID});
  const {code}=compile(parse(source).descriptor.template.content,{mode:'function',prefixIdentifiers:true});
  component.render=new Function('Vue',code)(Vue);component.watch={};
  const initial=component.data();
  component.data=()=>({...initial,open:true,mode:'compensation',method:'deposit',summary:{original_total:'500',compensation_total:'100',total:'400',paid:'400',balance:'0',status:'paid'}});
  const app=Vue.createSSRApp(component,{orderId:23,canManage:true,beforeRecord:async()=>true});
  app.component('HelpHint',{props:['caption','content'],render(){return Vue.h('button', {type:'button', title:this.content}, '?')}});
  app.config.globalProperties.$t=value=>value;
  const context={};await renderToString(app,context);
  assert.ok(context.teleports.body.includes('value="deposit"'));
  assert.ok(context.teleports.body.includes('without creating a new debt'));
  assert.ok(context.teleports.body.includes('Original order total'));
  assert.ok(context.teleports.body.includes('After compensation'));
});

test('fully compensated orders show a distinct settled label',()=>{
  const component=new Function('axios','clearCacheByPrefix','crypto',script)({},()=>{},{randomUUID});
  assert.equal(component.computed.statusLabel.call({summary:{compensation_total:'500',total:'0.00',paid:'0.00',status:'paid'}}),'Fully compensated');
});
