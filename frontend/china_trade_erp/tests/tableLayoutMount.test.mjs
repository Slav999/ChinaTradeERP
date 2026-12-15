import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import * as Vue from 'vue';
import {parse} from '@vue/compiler-sfc';
import {compile} from '@vue/compiler-dom';

const source = await readFile(new URL('../src/components/TableLayout.vue', import.meta.url), 'utf8');
const {descriptor} = parse(source);
const script = descriptor.scriptSetup.content.replace(/^import .*;\s*$/gm, '').replace(/^const props = defineProps\(.*\);\s*$/m, '');
const {code} = compile(descriptor.template.content, {mode:'function',prefixIdentifiers:true});
const render = new Function('Vue', code)(Vue);
const utilitySource = await readFile(new URL('../src/utils/tableLayout.js', import.meta.url), 'utf8');
const utilities = await import('data:text/javascript;base64,' + Buffer.from(utilitySource).toString('base64'));

function environment(desktop = true, api = {get:async()=>({data:null})}, cards = false) {
  const root = Vue.markRaw({tag:'root',children:[]}), warnings = [];
  const find = (node, predicate) => {
    if (predicate(node)) return node;
    for (const child of node.children || []) { const found = find(child,predicate); if (found) return found; }
    return null;
  };
  let operations=0;
  const remove = node => { if(++operations>1000) throw Error('Too many renderer operations'); if (node.parent) { const at=node.parent.children.indexOf(node); if(at>=0) node.parent.children.splice(at,1); node.parent=null; } };
  const renderer = Vue.createRenderer({
    createElement:tag=>Vue.markRaw({tag,props:{},children:[]}), createText:text=>Vue.markRaw({text}), createComment:comment=>Vue.markRaw({comment}),
    setText:(node,text)=>{node.text=text;}, setElementText:(node,text)=>{node.text=text;node.children=[];},
    parentNode:node=>node.parent, nextSibling:node=>node.parent?.children[node.parent.children.indexOf(node)+1] || null,
    patchProp:(node,key,old,value)=>{node.props[key]=value;}, remove,
    insert(node,parent,anchor=null) { if(++operations>500) throw Error('Too many inserts'); assert.ok(parent,'Teleport destination must already be in the document'); remove(node); node.parent=parent; const at=parent.children.indexOf(anchor); parent.children.splice(at<0?parent.children.length:at,0,node); },
    querySelector:selector=>find(root,node=>node.props?.id===selector.slice(1)),
  });
  const component = {
    props:['definitions','tableKey','toolbarId','compact'], render,
    setup(props) {
      return new Function('props','Vue','axios','accessState','window','document','normalizeLayout','visibleColumns','moveColumn','shiftVisibleColumn',
        'const {computed,onBeforeUnmount,onMounted,ref,watch}=Vue;\n'+script+'\nreturn {mounted,desktop,layout,ready,settingsOpen,settingsRoot,error,saving,visible,selectable,load,persist,retry,toggleColumn,shiftColumn,dragStart,drop,dragEnd};')(
        props,Vue,api,{user:{id:1}},{matchMedia:()=>({matches:desktop,addEventListener(){},removeEventListener(){}})},
        {addEventListener(){},removeEventListener(){}},utilities.normalizeLayout,utilities.visibleColumns,utilities.moveColumn,utilities.shiftVisibleColumn);
    },
  };
  const page = id => ({render:()=>Vue.h('section',[
    Vue.h('span',{id:'toolbar-'+id}),
    Vue.h(component,{toolbarId:'toolbar-'+id,tableKey:id,definitions:[{key:'number',label:'Order#'},{key:'status',label:'Status'}]},
      {default:({columns})=>Vue.h('table',{},[Vue.h('thead',{},[Vue.h('tr',{},columns.map(column=>Vue.h('th',{},column.key)))])]), ...(cards ? {mobile:()=>Vue.h('article',{'data-mobile-card':true},'Order №23')} : {})}),
  ])});
  const route = Vue.ref('supplier_orders'), pages = {supplier_orders:page('supplier_orders'),products:page('products')};
  const app=renderer.createApp({render:()=>Vue.h(pages[route.value],{key:route.value})});
  app.component('HelpHint',{props:['caption','content'],render(){return Vue.h('button',{type:'button',title:this.content},'?')}});
  app.config.globalProperties.$t=value=>value;
  app.config.warnHandler=message=>warnings.push(message);
  app.config.errorHandler=error=>{throw error;};
  return {app,root,route,warnings,find};
}

test('desktop table mounts before preferences load and toolbar mounts only after its destination exists', async()=>{
  const env=environment(true,{get:()=>new Promise(()=>{})});
  env.app.mount(env.root);
  assert.ok(env.find(env.root,node=>node.tag==='table'),'Pending preferences must not hide the table');
  await Vue.nextTick();
  const target=env.find(env.root,node=>node.props?.id==='toolbar-supplier_orders');
  assert.ok(env.find(target,node=>node.tag==='button'),'Settings button is mounted in the page toolbar');
  assert.deepEqual(env.warnings,[]);
  env.app.unmount();
});

test('switching between table pages and leaving them does not break Vue navigation',async()=>{
  const env=environment();
  env.app.mount(env.root); await Vue.nextTick();
  env.route.value='products'; await Vue.nextTick(); await Vue.nextTick();
  assert.ok(env.find(env.root,node=>node.props?.id==='toolbar-products'));
  assert.ok(env.find(env.root,node=>node.tag==='table'));
  assert.equal(env.find(env.root,node=>node.props?.id==='toolbar-supplier_orders'),null);
  assert.deepEqual(env.warnings,[]);
  env.app.unmount();
});

test('mobile and failed settings requests still render the original table',async()=>{
  for (const desktop of [false,true]) {
    const env=environment(desktop,{get:async()=>{throw Error('offline');}});
    env.app.mount(env.root); await Vue.nextTick(); await Vue.nextTick();
    assert.ok(env.find(env.root,node=>node.tag==='table'));
    if (!desktop) assert.equal(Boolean(env.find(env.root,node=>node.props?.title==='Table columns')),false);
    assert.deepEqual(env.warnings,[]);
    env.app.unmount();
  }
});


test('mobile slot shows cards instead of the table while desktop still shows the table', async()=>{
  for (const desktop of [false,true]) {
    const env=environment(desktop,{get:async()=>({data:{order:['status','number'],hidden:['number']}})},true);
    env.app.mount(env.root); await Vue.nextTick(); await Vue.nextTick();
    assert.equal(Boolean(env.find(env.root,node=>node.tag==='table')),desktop);
    assert.equal(Boolean(env.find(env.root,node=>node.props?.['data-mobile-card'])),!desktop);
    assert.deepEqual(env.warnings,[]);
    env.route.value='products'; await Vue.nextTick();
    assert.equal(Boolean(env.find(env.root,node=>node.tag==='table')),desktop);
    env.app.unmount();
  }
});
