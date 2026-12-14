import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import * as Vue from 'vue'
import { parse } from '@vue/compiler-sfc'
import { compile } from '@vue/compiler-dom'
import { renderToString } from '@vue/server-renderer'

const statusSource = await readFile(new URL('../src/utils/statusHelp.js', import.meta.url), 'utf8')
const { systemStatusHelp } = await import('data:text/javascript;base64,' + Buffer.from(statusSource).toString('base64'))

test('system status explanations follow immutable codes, not edited names or colors', () => {
  const status = { is_system: true, code: 'received', name: 'Received', color: '#123456' }
  const original = systemStatusHelp(status, 'supplier')
  assert.deepEqual(systemStatusHelp({ ...status, name: 'Совсем другое имя', color: '#ffffff' }, 'supplier'), original)
  assert.ok(original.body.includes('брак'))
  assert.equal(systemStatusHelp({ ...status, is_system: false }, 'supplier'), null)
  assert.equal(systemStatusHelp({ ...status, code: 'custom' }, 'supplier'), null)
})

test('all standard statuses have bilingual explanations and order types stay distinct', () => {
  const codes = {
    supplier: ['awaiting_proforma', 'proforma_received', 'payment_pending', 'in_production', 'awaiting_shipment', 'shipped', 'departed_china', 'received', 'cancelled'],
    customer: ['new', 'in_progress', 'shipped', 'completed', 'cancelled'],
    counterparty: ['new', 'active', 'blocked'],
  }
  for (const [kind, values] of Object.entries(codes)) for (const code of values) {
    const hint = systemStatusHelp({ is_system: true, code }, kind)
    for (const field of ['title', 'titleEn', 'body', 'bodyEn']) assert.ok(hint?.[field], `${kind}:${code}:${field}`)
  }
  assert.notEqual(systemStatusHelp({ is_system: true, code: 'shipped' }, 'supplier').body, systemStatusHelp({ is_system: true, code: 'shipped' }, 'customer').body)
})

const source = await readFile(new URL('../src/components/ImportPreviewButton.vue', import.meta.url), 'utf8')
const descriptor = parse(source).descriptor
const script = descriptor.scriptSetup.content.replace(/^import .*$/gm, '')
function preview() {
  const cleanup = [], accessState = Vue.reactive({ user: { id: 1, company_id: 1 } })
  const document = { activeElement: null, body: { style: { overflow: '' } } }
  const state = new Function('Vue', 'defineProps', 'accessState', 'txt', 'document', 'cleanup',
    'const defineEmits=()=>()=>{};const {computed,nextTick,ref,watch}=Vue;const onBeforeUnmount=fn=>cleanup.push(fn);\n' + script + '\nreturn {kind:"products",submit,download,checked,file,busy,done,visible,fileName,error,dialog,titleId,fileId,label,buttonLabel,open,close,choose,onKey};')(
    Vue, () => ({ kind: 'products' }), accessState, (ru) => ru, document, cleanup)
  return { ...state, accessState, document, cleanup: () => cleanup.forEach(fn => fn()) }
}

test('import preview accepts Excel names without reading or uploading file contents', async () => {
  const env = preview()
  await env.open()
  const file = { name: 'products.xlsx', text: () => assert.fail('Preview must not read the file'), arrayBuffer: () => assert.fail('Preview must not read the file') }
  env.choose({ target: { files: [file] } })
  assert.equal(env.fileName.value, 'products.xlsx')
  assert.equal(env.error.value, '')
  env.choose({ target: { files: [{ name: 'invalid.exe' }], value: 'invalid.exe' } })
  assert.equal(env.fileName.value, '')
  assert.ok(env.error.value)
  env.cleanup()
})

test('import preview closes and clears the selected filename on company change', async () => {
  const env = preview()
  await env.open()
  env.choose({ target: { files: [{ name: 'orders.xls' }] } })
  env.accessState.user.company_id = 2
  await Vue.nextTick()
  assert.equal(env.visible.value, false)
  assert.equal(env.fileName.value, '')
  assert.equal(env.document.body.style.overflow, '')
  env.cleanup()
})

test('import has a short generic title and requires validation before enabling import', async () => {
  const env = preview()
  await env.open()
  const render = new Function('Vue', compile(descriptor.template.content, { mode: 'function', prefixIdentifiers: true }).code)(Vue)
  const ssr = {}
  await renderToString(Vue.createSSRApp({ setup: () => ({ ...env, txt: ru => ru }), render }), ssr)
  assert.match(ssr.teleports.body, /<button[^>]*disabled[^>]*>Импортировать<\/button>/)
  assert.match(ssr.teleports.body, /class="h5 mb-0">Импорт<\/h2>/)
  assert.ok(!ssr.teleports.body.includes('МоегоСклада'))
  assert.ok(!ssr.teleports.body.includes('окно подготовки'))
  env.cleanup()
})
