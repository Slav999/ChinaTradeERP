import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { randomUUID } from 'node:crypto'
import * as Vue from 'vue'
import { parse } from '@vue/compiler-sfc'
import { compile } from '@vue/compiler-dom'
import { renderToString } from '@vue/server-renderer'

const source = await readFile(new URL('../src/help.js', import.meta.url), 'utf8')
const formattingSource = await readFile(new URL('../src/utils/helpFormatting.js', import.meta.url), 'utf8')
const { helpTextParts } = await import('data:text/javascript;base64,' + Buffer.from(formattingSource).toString('base64'))
const textSource = await readFile(new URL('../src/components/HelpText.vue', import.meta.url), 'utf8')
const answerSource = await readFile(new URL('../src/components/HelpAnswer.vue', import.meta.url), 'utf8')
const renderTemplate = value => new Function('Vue', compile(parse(value).descriptor.template.content, { mode: 'function', prefixIdentifiers: true }).code)(Vue)
const HelpText = { props: ['text'], setup: props => ({ parts: Vue.computed(() => helpTextParts(props.text)) }), render: renderTemplate(textSource) }
const answerScript = parse(answerSource).descriptor.scriptSetup.content.replace(/^import .*$/gm, '')
function makeHelpAnswer(env) {
  return { props: ['article'], emits: ['topic'], components: { HelpText }, setup: props => new Function('Vue', 'defineProps', 'defineEmits', 'allowedArticles', 'helpRelated', 'setupSectionTopics', 'helpText', 'const {computed}=Vue;\n' + answerScript + '\nreturn {body,related,linksForBlock,helpText};')(
    Vue, () => props, () => {}, env.allowedArticles, env.helpRelated, env.setupSectionTopics, env.helpText), render: renderTemplate(answerSource) }
}
const script = source.replace(/^import .*$/gm, '').replaceAll('export ', '')
function catalog(permissions = []) {
  const accessState = Vue.reactive({ user: { id: 1, company_id: 1, permissions } })
  const languageState = Vue.reactive({ locale: 'ru' })
  const codes = ['SUPPLIER_ORDERS_VIEW', 'SUPPLIER_ORDERS_MANAGE', 'PURCHASE_PRICE_VIEW', 'CUSTOMER_ORDERS_VIEW', 'SALE_PRICE_VIEW', 'PRODUCTS_VIEW', 'COST_PRICE_VIEW', 'WAREHOUSE_VIEW', 'COUNTERPARTIES_VIEW', 'COMPANY_SETTINGS_MANAGE', 'FINANCIAL_REPORTS_VIEW']
  const P = Object.fromEntries(codes.map(c => [c, c]))
  const helpers = new Function('reactive', 'watch', 'languageState', 'hasPermission', 'accessState', 'P', script + '\nreturn {helpState,helpMemory,supportDraft,openHelp,helpText,allowedArticles,currentHelpTopic,helpArticles,fieldHints,helpGroups,helpGroupForTopic,helpRelated,setupSectionTopics};')(
    Vue.reactive, Vue.watch, languageState, (code, user) => user.permissions.includes(code), accessState, P)
  return { ...helpers, accessState, languageState, codes }
}
const HelpAnswer = makeHelpAnswer(catalog(['COMPANY_SETTINGS_MANAGE', 'COST_PRICE_VIEW', 'PURCHASE_PRICE_VIEW', 'WAREHOUSE_VIEW', 'SUPPLIER_ORDERS_VIEW', 'PRODUCTS_VIEW']))

test('help hides financial articles from warehouse and sales-only users', () => {
  const env = catalog(['WAREHOUSE_VIEW', 'SALE_PRICE_VIEW'])
  const ids = () => env.allowedArticles().map(a => a.id)
  assert.ok(ids().includes('warehouse'))
  assert.ok(ids().includes('order-prices'))
  assert.ok(!ids().includes('pricing'))
  assert.ok(!ids().includes('supplier-payment'))
  assert.ok(!ids().includes('settings'))
  env.accessState.user.permissions.push('COST_PRICE_VIEW')
  assert.ok(!ids().includes('pricing'), 'Cost view alone must not reveal the purchase breakdown')
  env.accessState.user.permissions.push('PURCHASE_PRICE_VIEW')
  assert.ok(ids().includes('pricing'))
})

test('getting started is visible only to the owner and company administrators', () => {
  const env = catalog(['COMPANY_SETTINGS_MANAGE'])
  const visible = () => env.allowedArticles().some(a => a.id === 'start')
  assert.equal(visible(), false, 'Settings permission alone does not make a manager an owner')
  env.accessState.user.is_company_admin = true
  assert.equal(visible(), true)
  env.accessState.user.is_company_admin = false
  env.accessState.user.is_company_owner = true
  assert.equal(visible(), true)
  env.accessState.user.is_company_owner = false
  assert.equal(visible(), false)
  assert.ok(!env.helpArticles.some(a => a.id === 'supplier-payment'))
})

test('field hints explain setup and supplier payment without separate long articles', () => {
  const env = catalog()
  for (const key of ['prepayment', 'payment-card', 'payment-stage', 'company-logo', 'china-address', 'stock-lead', 'stock-history', 'stock-timezone', 'stock-reminder', 'rate-cny', 'rate-usd', 'delivery-tariff', 'internal-logistics', 'sale-tax', 'acquiring', 'packaging', 'markup', 'directories']) {
    const hint = env.fieldHints[key]
    assert.ok(hint, key)
    for (const name of ['title', 'titleEn', 'body', 'bodyEn']) assert.ok(hint[name], `${key}:${name}`)
  }
})

test('every help topic has both languages and navigation resolves details and sample routes', () => {
  const env = catalog()
  assert.equal(new Set(env.helpArticles.map(a => a.id)).size, env.helpArticles.length)
  for (const a of env.helpArticles) for (const key of ['title', 'titleEn', 'body', 'bodyEn']) assert.ok(a[key], `${a.id}:${key}`)
  assert.equal(env.currentHelpTopic('/samples-trips/12'), 'samples')
  assert.equal(env.currentHelpTopic('/supplier-orders/new'), 'supplier')
  assert.equal(env.currentHelpTopic('/customer-orders/2'), 'customer')
  assert.equal(env.helpText('Русский', 'English'), 'Русский')
  env.languageState.locale = 'en'
  assert.equal(env.helpText('Русский', 'English'), 'English')
  env.openHelp('warehouse', true)
  assert.deepEqual({ ...env.helpState }, { open: true, topic: 'warehouse', support: true })
})

const supportSource = await readFile(new URL('../src/components/SupportPanel.vue', import.meta.url), 'utf8')
const supportScript = supportSource.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/gm, '')
async function support(api) {
  const env = catalog(['WAREHOUSE_VIEW'])
  const cleanup = []
  const component = new Function('Vue', 'axios', 'accessState', 'languageState', 'allowedArticles', 'txt', 'openHelp', 'supportDraft', 'crypto', 'document', 'setInterval', 'clearInterval', 'cleanup',
    'const defineEmits=()=>()=>{},defineExpose=()=>{}; const {computed,ref,watch,nextTick}=Vue; const onBeforeUnmount=fn=>cleanup.push(fn);\n' + supportScript + '\nreturn {ask,questions,thread,accepted,allowed,body,messages,send,sending,sendError,load,loadOlder,before};')(
    Vue, api, env.accessState, env.languageState, env.allowedArticles, env.helpText, env.openHelp, env.supportDraft, { randomUUID }, { hidden: false, addEventListener(){}, removeEventListener(){} }, () => 1, () => {}, cleanup)
  await new Promise(resolve => setImmediate(resolve))
  return { ...env, ...component, cleanup: () => cleanup.forEach(fn => fn()) }
}

test('support retries a lost response with the same key and preserves the draft on failure', async () => {
  const keys = []
  const env = await support({
    get: async url => ({ data: url.endsWith('progress/') ? { can_contact_support: true } : { results: [], before: null } }),
    post: async (url, body) => { keys.push(body.request_id); if (keys.length === 1) throw Error('offline'); return { data: { id: 1, body: body.body } } },
  })
  env.body.value = 'Need help'
  await env.send()
  assert.equal(env.body.value, 'Need help')
  assert.ok(env.sendError.value)
  await env.send()
  assert.equal(keys[0], keys[1])
  assert.equal(env.body.value, '')
  assert.equal(env.messages.value.length, 1)
  env.cleanup()
})

test('a late support response cannot leak messages into another company', async () => {
  let resolve
  const env = await support({
    get: async url => ({ data: url.endsWith('progress/') ? { can_contact_support: true } : { results: [], before: null } }),
    post: () => new Promise(done => { resolve = done }),
  })
  env.body.value = 'Company one question'
  const pending = env.send()
  env.accessState.user = { id: 2, company_id: 2, permissions: [] }
  await Vue.nextTick()
  resolve({ data: { id: 999, body: 'Company one private response' } })
  await pending
  assert.deepEqual(env.messages.value, [])
  assert.equal(env.body.value, '')
  env.cleanup()
})

test('manager support panel never fetches correspondence or posts a message', async () => {
  const env = await support({
    get: async url => { assert.ok(url.endsWith('progress/')); return { data: { can_contact_support: false } } },
    post: async () => assert.fail('Manager must not post'),
  })
  env.body.value = 'Blocked'
  await env.send()
  assert.equal(env.allowed.value, false)
  env.cleanup()
})

test('support draft survives component closure and clears when switching identity', async () => {
  const env = await support({ get: async url => ({ data: url.endsWith('progress/') ? { can_contact_support: true } : { results: [], before: null } }) })
  env.body.value = 'Keep this draft while reading FAQ'
  env.cleanup()
  assert.equal(env.supportDraft.body, 'Keep this draft while reading FAQ')
  env.accessState.user = { id: 8, company_id: 8, permissions: [] }
  assert.equal(env.supportDraft.body, '')
})

test('changing permissions rechecks support access without waiting for polling', async () => {
  let allowed = true
  const env = await support({ get: async url => ({ data: url.endsWith('progress/') ? { can_contact_support: allowed } : { results: [], before: null } }) })
  assert.equal(env.allowed.value, true)
  allowed = false
  env.accessState.user.is_company_admin = false
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(env.allowed.value, false)
  env.cleanup()
})

const centerSource = await readFile(new URL('../src/components/HelpCenter.vue', import.meta.url), 'utf8')
const centerScript = centerSource.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/gm, '')
async function center() {
  const env = catalog(['PRODUCTS_VIEW'])
  const route = Vue.reactive({ path: '/products', meta: {} })
  const dom = { hidden: false, activeElement: { matches: () => false }, body: { style: { overflow: '' } }, querySelector: () => null }
  const actions = [], cleanup = [], destinations = [], events = []
  const controller = new Function('Vue', 'useRoute', 'useRouter', 'axios', 'accessState', 'allowedArticles', 'currentHelpTopic', 'helpState', 'txt', 'openHelp', 'document', 'setInterval', 'clearInterval', 'cleanup', 'window', 'CustomEvent', 'helpMemory', 'helpGroups', 'helpGroupForTopic',
    'const {computed,nextTick,ref,watch}=Vue; const onBeforeUnmount=fn=>cleanup.push(fn);\n' + centerScript + '\nreturn {canSupport,maybeRemind,reminderVisible,due,articles,selected,dismiss,select,title,contactSupport,close,onKey,blocked,dialog,scrollBody,rememberScroll,groups,toggleGroup,jumpToTopic};')(
    Vue, () => route, () => ({ push: path => destinations.push(path) }),
    { get: async () => ({ data: { reminder_due: true } }), post: async (url, data) => { actions.push(data.action); return { data: { accepted: true } } } },
    env.accessState, env.allowedArticles, env.currentHelpTopic, env.helpState, env.helpText, env.openHelp, dom, () => 1, () => {}, cleanup,
    { dispatchEvent: event => events.push(event.type) }, class { constructor(type) { this.type = type } }, env.helpMemory, env.helpGroups, env.helpGroupForTopic)
  await new Promise(resolve => setImmediate(resolve))
  return { ...env, ...controller, route, dom, actions, destinations, events, cleanup: () => cleanup.forEach(fn => fn()) }
}

test('help reminder waits for a quiet list page and never interrupts editing or an open form', async () => {
  const env = await center()
  env.route.path = '/customer-orders/new'
  await env.maybeRemind()
  env.route.path = '/products'
  env.dom.querySelector = () => ({})
  await env.maybeRemind()
  env.dom.querySelector = () => null
  env.dom.activeElement.matches = () => true
  await env.maybeRemind()
  assert.deepEqual(env.actions, [])
  env.dom.activeElement.matches = () => false
  await env.maybeRemind()
  assert.deepEqual(env.actions, ['shown'])
  assert.equal(env.reminderVisible.value, true)
  await env.maybeRemind()
  assert.deepEqual(env.actions, ['shown'])
  env.cleanup()
})

test('help has no section navigation or search', async () => {
  const env = await center()
  env.helpState.topic = 'products'
  env.route.path = '/customer-orders/23'
  assert.ok(!centerSource.includes('Открыть раздел'))
  assert.ok(!centerSource.includes('help-search'))
  assert.ok(!centerSource.includes('type="search"'))
  const article = env.articles.value.find(a => a.id === 'products')
  assert.equal(env.title(article), 'Как заполнить товар?')
  env.languageState.locale = 'en'
  assert.equal(env.title(article), 'Adding a product?')
  env.cleanup()
})

test('reopening from the logo restores the question and scroll; an explicit hint opens its own topic', async () => {
  const env = await center()
  env.openHelp('notes')
  await Vue.nextTick(); await Vue.nextTick()
  env.scrollBody.value = { scrollTop: 280 }
  env.close()
  await Vue.nextTick()
  env.scrollBody.value = { scrollTop: 0 }
  env.route.path = '/warehouse'
  env.openHelp()
  await Vue.nextTick(); await Vue.nextTick()
  assert.equal(env.selected.value.id, 'notes')
  assert.equal(env.scrollBody.value.scrollTop, 280)
  env.close(); await Vue.nextTick()
  env.openHelp('products')
  await Vue.nextTick(); await Vue.nextTick()
  assert.equal(env.selected.value.id, 'products')
  env.cleanup()
})

test('help view memory clears when the company changes', () => {
  const env = catalog()
  Object.assign(env.helpMemory, { visited: true, scrollTop: 100, collapsed: true })
  env.accessState.user.company_id = 9
  assert.equal(env.helpMemory.visited, false)
  assert.equal(env.helpMemory.scrollTop, 0)
})

test('help accordion opens one answer, closes the previous one and allows closing all', async () => {
  const env = await center()
  await env.select('notes')
  assert.equal(env.selected.value.id, 'notes')
  await env.select('products')
  assert.equal(env.selected.value.id, 'products')
  await env.select('products')
  assert.equal(env.selected.value, undefined)
  for (const article of env.allowedArticles()) assert.ok(env.title(article).endsWith('?'))
  env.cleanup()
})

test('support link closes help and requests the existing support chat', async () => {
  const env = await center()
  env.accessState.user.is_company_owner = true
  env.helpState.open = true
  await Vue.nextTick()
  await env.contactSupport()
  assert.equal(env.helpState.open, false)
  assert.deepEqual(env.events, ['chat-open-support'])
  env.cleanup()
})

test('help renders the answer inside its question, with no support tab or section banner', async () => {
  const env = await center()
  env.accessState.user.is_company_owner = true
  env.helpState.open = true
  await Vue.nextTick()
  const render = new Function('Vue', compile(parse(centerSource).descriptor.template.content, { mode: 'function', prefixIdentifiers: true }).code)(Vue)
  const ssr = {}
  const app = Vue.createSSRApp({ setup: () => ({ ...env, txt: env.helpText }), render })
  app.component('HelpAnswer', HelpAnswer)
  await renderToString(app, ssr)
  const html = ssr.teleports.body
  const item = html.match(/<article class="accordion-item">[\s\S]*?id="help-question-products"[\s\S]*?<\/article>/)?.[0]
  assert.ok(item?.includes('id="help-answer-products"'))
  assert.equal((html.match(/class="accordion-body"/g) || []).length, 1)
  assert.ok(html.includes('href="#support-chat"'))
  assert.ok(!html.includes('Вопросы и поддержка'))
  assert.ok(!html.includes('Об этом разделе'))
  env.cleanup()
})

test('every topic belongs to exactly one group and empty or forbidden groups are hidden', async () => {
  const env = await center()
  const assigned = env.helpGroups.flatMap(group => group.topics)
  assert.equal(new Set(assigned).size, assigned.length)
  assert.deepEqual([...assigned].sort(), env.helpArticles.map(a => a.id).sort())
  assert.ok(!env.groups.value.some(group => group.id === 'suppliers'))
  assert.ok(env.groups.value.every(group => group.articles.length > 0))
  env.cleanup()
})

test('outer groups and inner questions collapse independently and group choice survives reopening', async () => {
  const env = await center()
  env.openHelp('products'); await Vue.nextTick(); await Vue.nextTick()
  assert.equal(env.helpMemory.group, 'stock')
  await env.toggleGroup('team')
  assert.equal(env.helpMemory.group, 'team')
  assert.equal(env.selected.value, undefined, 'Switching groups must show questions without an open answer')
  await env.select('notes')
  env.close(); await Vue.nextTick()
  env.openHelp(); await Vue.nextTick(); await Vue.nextTick()
  assert.equal(env.helpMemory.group, 'team')
  assert.equal(env.selected.value.id, 'notes')
  await env.toggleGroup('team')
  assert.equal(env.helpMemory.group, '')
  env.close(); await Vue.nextTick()
  env.openHelp(); await Vue.nextTick(); await Vue.nextTick()
  assert.equal(env.helpMemory.group, '')
  env.cleanup()
})

test('help labels render in bold and action names get a chip without interpreting HTML', async () => {
  const article = { id: 'links', body: 'Ссылка поставщику — откройте «Ссылки → Ссылка поставщика».\n\nСсылка плательщику — <img src=x onerror=alert(1)>' }
  const html = await renderToString(Vue.createSSRApp({ render: () => Vue.h(HelpAnswer, { article }) }))
  assert.match(html, /<strong>[\s\S]*Ссылка поставщику[\s\S]*?<\/strong>/)
  assert.match(html, /class="help-action"[^>]*>Ссылки → Ссылка поставщика<\/span>/)
  assert.ok(html.includes('&lt;img'))
  assert.ok(!html.includes('<img'))
})

test('all supplier and customer questions remain visible to an administrator regardless of an old search value', async () => {
  const env = await center()
  env.accessState.user.permissions = [...env.codes]
  env.accessState.user.is_company_admin = true
  env.helpMemory.search = 'Как принять товар'
  assert.deepEqual(env.groups.value.find(g => g.id === 'suppliers').articles.map(a => a.id), ['supplier-create', 'supplier', 'links', 'delivery', 'samples', 'supplier-reports'])
  assert.deepEqual(env.groups.value.find(g => g.id === 'customers').articles.map(a => a.id), ['customer', 'order-prices', 'settlements', 'customer-reports'])
  env.helpState.open = true; await Vue.nextTick(); await Vue.nextTick()
  const render = renderTemplate(centerSource)
  for (const [group, ids] of [['suppliers', ['supplier-create', 'supplier', 'links', 'delivery', 'samples', 'supplier-reports']], ['customers', ['customer', 'order-prices', 'settlements', 'customer-reports']]]) {
    if (env.helpMemory.group !== group) await env.toggleGroup(group)
    const app = Vue.createSSRApp({ setup: () => ({ ...env, txt: env.helpText }), render })
    app.component('HelpAnswer', HelpAnswer)
    const ssr = {}; await renderToString(app, ssr)
    for (const id of ids) assert.ok(ssr.teleports.body.includes(`id="help-question-${id}"`), id)
  }
  env.cleanup()
})

test('getting started owns setup guidance without a duplicate company settings question', async () => {
  const env = catalog(['COMPANY_SETTINGS_MANAGE'])
  assert.ok(!env.helpArticles.some(a => a.id === 'settings'))
  assert.deepEqual(env.helpGroups.find(group => group.id === 'setup').topics, ['start', 'access'])
  const article = env.helpArticles.find(a => a.id === 'start')
  const html = await renderToString(Vue.createSSRApp({ render: () => Vue.h(HelpAnswer, { article }) }))
  for (const label of ['Контроль остатков', 'Ценообразование', 'Справочники']) assert.ok(html.includes(label))
  assert.ok(env.fieldHints['company-settings'].body.includes('Логотип'))
})

test('related links jump across groups and open the requested answer even when it was collapsed', async () => {
  const env = await center()
  env.accessState.user.permissions = [...env.codes]
  await env.toggleGroup('setup')
  assert.equal(env.selected.value, undefined)
  await env.jumpToTopic('pricing')
  assert.equal(env.helpMemory.group, 'stock')
  assert.equal(env.selected.value.id, 'pricing')
  await env.select('pricing')
  assert.equal(env.selected.value, undefined)
  await env.jumpToTopic('pricing')
  assert.equal(env.selected.value.id, 'pricing')
  env.cleanup()
})

test('getting started links to the price formula and hides topics without financial access', async () => {
  const env = catalog(['COMPANY_SETTINGS_MANAGE', 'COST_PRICE_VIEW', 'PURCHASE_PRICE_VIEW'])
  const article = env.helpArticles.find(a => a.id === 'start')
  const render = () => renderToString(Vue.createSSRApp({ render: () => Vue.h(makeHelpAnswer(env), { article }) }))
  assert.ok((await render()).includes('href="#help-question-pricing"'))
  env.accessState.user.permissions = ['COMPANY_SETTINGS_MANAGE']
  assert.ok(!(await render()).includes('href="#help-question-pricing"'))
})

test('supplier creation retains its directly related workflow links', async () => {
  const env = catalog(['COMPANY_SETTINGS_MANAGE', 'SUPPLIER_ORDERS_VIEW', 'SUPPLIER_ORDERS_MANAGE'])
  const render = id => renderToString(Vue.createSSRApp({ render: () => Vue.h(makeHelpAnswer(env), { article: env.helpArticles.find(a => a.id === id) }) }))
  const supplier = await render('supplier-create')
  assert.ok(supplier.includes('href="#help-question-supplier"'))
  assert.ok(supplier.includes('href="#help-question-links"'))
})

test('report help belongs to the matching section and respects section access', () => {
  const env = catalog(['WAREHOUSE_VIEW', 'FINANCIAL_REPORTS_VIEW', 'CUSTOMER_ORDERS_VIEW'])
  const ids = env.allowedArticles().map(a => a.id)
  assert.ok(ids.includes('analytics'))
  assert.ok(ids.includes('customer-reports'))
  assert.ok(!ids.includes('supplier-reports'))
  assert.equal(env.helpGroupForTopic('supplier-reports'), 'suppliers')
  assert.equal(env.helpGroupForTopic('customer-reports'), 'customers')
  assert.equal(env.helpGroupForTopic('analytics'), 'stock')
})

test('report help identifies the date fields inside analytics and actual order payment controls', () => {
  const env = catalog(envPermissions())
  const report = env.helpArticles.find(a => a.id === 'customer-reports')
  assert.ok(report.body.includes('окне «Отчёт по покупателям»'))
  assert.ok(report.body.includes('«Дата заказа с»'))
  assert.ok(report.body.includes('кнопку статуса оплаты'))
  assert.ok(!env.helpArticles.find(a => a.id === 'access').body.includes('Отдел и должность'))
  assert.ok(!env.helpArticles.find(a => a.id === 'analytics').body.includes('отдельного финансового отчёта нет'))
  for (const id of ['products','counterparties']) assert.ok(env.helpArticles.find(a => a.id === id).body.includes('Экспорт'))
  function envPermissions() { return ['FINANCIAL_REPORTS_VIEW','CUSTOMER_ORDERS_VIEW','PRODUCTS_VIEW','COUNTERPARTIES_VIEW'] }
})

test('support saves quick answers and retrieves them after reopening without replacing the draft', async () => {
  const rows = []
  const api = {
    get: async url => ({data: url.endsWith('progress/') ? {can_contact_support:true} :
      url.endsWith('quick/') ? [{slug:'pricing'},{slug:'counterparties'}] : {results:rows}}),
    post: async (url, payload) => {
      assert.equal(url, '/api/help/quick/')
      assert.ok(payload.request_id)
      rows.push({id:rows.length+1,body:payload.slug},{id:rows.length+2,bot:true})
    }
  }
  const env = await support(api)
  env.body.value='draft'
  assert.equal(env.questions.value.length,2)
  for (const q of env.questions.value) await env.ask(q)
  assert.equal(env.thread.value.length,4)
  assert.equal(env.body.value,'draft')
  env.cleanup()
  const reopened = await support(api)
  assert.equal(reopened.thread.value.filter(m=>m.bot).length,2)
  reopened.cleanup()
})
test('manager cannot open support and old help position expires', async () => {
  const env=await center()
  await env.contactSupport()
  assert.deepEqual(env.events,[])
  env.openHelp('chat')
  await Vue.nextTick()
  env.close()
  await Vue.nextTick()
  env.openHelp()
  assert.equal(env.helpState.topic,'chat')
  await Vue.nextTick()
  env.close()
  await Vue.nextTick()
  env.helpMemory.closedAt=Date.now()-1800001
  env.openHelp()
  await Vue.nextTick()
  assert.equal(env.helpState.topic,'products')
  env.cleanup()
})
