import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import * as Vue from 'vue'
import { compile } from '@vue/compiler-dom'
import { renderToString } from '@vue/server-renderer'

const source=await readFile(new URL('../src/components/HelpHint.vue',import.meta.url),'utf8')
const script=source.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/gm,'')
const template=source.match(/<template>([\s\S]*?)<\/template>/)[1]
const catalogSource=(await readFile(new URL('../src/help.js',import.meta.url),'utf8')).replace(/^import .*$/gm,'').replace(/export /g,'')
const statuses=await import('data:text/javascript;base64,'+Buffer.from(await readFile(new URL('../src/utils/statusHelp.js',import.meta.url),'utf8')).toString('base64'))
const catalog=new Function('reactive','watch','languageState','accessState','P',catalogSource+';return {fieldHints};')(
  value=>value,()=>{}, {locale:'ru'}, {user:null}, new Proxy({}, {get:(_,key)=>key}))
function hint(props,locale='ru') {
  const language=Vue.reactive({locale}), cleanups=[]
  const helpText=(ru,en)=>language.locale==='en'?en:ru
  const window={innerWidth:1200,innerHeight:900,addEventListener(){},removeEventListener(){}}
  const document={addEventListener(){},removeEventListener(){}}
  const input=Vue.reactive({topic:'',hint:'',status:null,kind:'',...props})
  const env=new Function('Vue','defineProps','allowedArticles','fieldHints','helpText','openHelp','systemStatusHelp','window','document','cleanups',
    'const {computed,nextTick,ref,watch}=Vue;const onBeforeUnmount=fn=>cleanups.push(fn);'+script+';return {article,label,summary,hoverText,shown,trigger,popover,position,popoverId,toggle,closeHint};')(
    Vue,()=>input,()=>[],catalog.fieldHints,helpText,()=>{},statuses.systemStatusHelp,window,document,cleanups)
  return {...env,input,language,helpText,cleanup:()=>cleanups.forEach(fn=>fn())}
}
const render=new Function('Vue',compile(template,{mode:'function',prefixIdentifiers:true}).code)(Vue)

test('hover explains the field and clicking shows the complete short explanation',async()=>{
  const env=hint({hint:'order-discount'})
  assert.equal(env.hoverText.value,'Применяется ко всему заказу и видна в PDF покупателя.')
  assert.notEqual(env.hoverText.value,env.label.value)
  env.trigger.value={getBoundingClientRect:()=>({left:100,top:100,bottom:120}),focus(){}}
  env.popover.value={getBoundingClientRect:()=>({height:120}),querySelector:()=>null}
  await env.toggle()
  const context={}
  const html=await renderToString(Vue.createSSRApp({setup:()=>({...env,...env.input}),render}),context)
  assert.ok(html.includes('title="Применяется ко всему заказу и видна в PDF покупателя."'))
  assert.ok(context.teleports.body.includes('Перед общей скидкой уберите скидки в отдельных строках.'))
  env.closeHint();assert.equal(env.shown.value,false)
  env.cleanup()
})

test('field and status hover text follows the selected language and remains concise',()=>{
  const env=hint({hint:'create-purchases'})
  assert.ok(env.summary.value.includes('Письма поставщикам не отправляются'))
  env.language.locale='en'
  assert.ok(env.summary.value.includes('does not send emails'))
  assert.ok(env.hoverText.value.length<180)
  env.input.hint='';env.input.status={is_system:true,code:'in_production',name:'Renamed'};env.input.kind='supplier'
  assert.ok(env.summary.value.includes('deposit'))
  assert.ok(!env.hoverText.value.includes('Renaming or recoloring'))
  assert.ok(env.hoverText.value.length<220)
  env.cleanup()
})

test('all visible field hints explain a specific rule rather than the beginning of an article',async()=>{
  const names=['SupplierOrderDetail','CustomerOrderDetail','ProfilePage','WarehousePage','SupplierOrdersPage','CustomerOrdersPage','ProductsPage','CounterpartyPage']
  const components=['ProductAddEditModal','OrderAnalyticsModal','CounterpartyResources','CustomerOrderPayments','CompanyChat','NotificationCenter','PersonalNotebook']
  for(const [folder,files] of [['views',names],['components',components]])for(const name of files){
    const body=await readFile(new URL(`../src/${folder}/${name}.vue`,import.meta.url),'utf8')
    assert.ok(!/<HelpHint[^>]*\btopic=/.test(body),name)
    for(const match of body.matchAll(/<HelpHint[^>]*\shint="([^"]+)"/g)) {
      const value=catalog.fieldHints[match[1]]
      assert.ok(value,`${name}:${match[1]}`)
      for(const locale of ['ru','en']) {
        const env=hint({hint:match[1]},locale)
        assert.ok(env.hoverText.value.length<=220,`${match[1]}:${locale}`)
        assert.ok(env.summary.value.length<=240,`${match[1]}:${locale}`)
        env.cleanup()
      }
    }
  }
})


test('inline field explanations retain their selected language and dynamic details', async () => {
  const env = hint({caption: 'Файл', content: 'PDF, PNG. До 5 МБ.', detail: ''})
  assert.equal(env.label.value, 'Файл')
  assert.equal(env.hoverText.value, 'PDF, PNG.')
  assert.equal(env.summary.value, 'PDF, PNG. До 5 МБ.')
  env.input.caption = '文件'
  env.input.content = '最多 5 MB'
  assert.equal(env.label.value, '文件')
  assert.equal(env.summary.value, '最多 5 MB')
  env.input.detail = 'PNG, PDF'
  assert.equal(env.summary.value, '最多 5 MB\nPNG, PDF')
  env.shown.value = true
  const context = {}
  await renderToString(Vue.createSSRApp({setup: () => ({...env, ...env.input}), render}), context)
  assert.ok(context.teleports.body.includes('最多 5 MB'))
  assert.ok(!context.teleports.body.includes('Read more'))
  assert.ok(source.includes('bi-question-circle'))
  assert.ok(!source.includes('bi-exclamation-circle'))
  env.cleanup()
})
