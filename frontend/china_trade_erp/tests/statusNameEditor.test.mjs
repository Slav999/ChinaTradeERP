import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import * as Vue from 'vue'
import { renderToString } from '@vue/server-renderer'
import { parse } from '@vue/compiler-sfc'
import { compile, parse as parseTemplate } from '@vue/compiler-dom'

const source = await readFile(new URL('../src/views/ProfilePage.vue', import.meta.url), 'utf8')
const descriptor = parse(source).descriptor
const script = descriptor.script.content.replace(/^import .*;\s*$/gm, '').replace('export default', 'return')
function context(locale = 'ru') {
  const languageState = { locale }
  const component = new Function('IconButton', 'languageState', script)({}, languageState)
  const ctx = { ...component.data(), $t: text => text }
  for (const [key, method] of Object.entries(component.methods)) ctx[key] = method.bind(ctx)
  Object.defineProperty(ctx, 'directoryLanguage', { get: () => component.computed.directoryLanguage.call(ctx) })
  Object.defineProperty(ctx, 'otherDirectoryLanguage', { get: () => component.computed.otherDirectoryLanguage.call(ctx) })
  return { ctx, languageState }
}

test('editing the main status name preserves the hidden translation and system name', () => {
  for (const locale of ['ru', 'en']) {
    const { ctx } = context(locale)
    ctx.fillSettingsDirectoryForm('supplierOrderStatus', { name: 'Shipped', display_name: locale === 'ru' ? 'Отгружен' : 'Shipped', translations: { ru: 'Отгружен', en: 'Shipped' }, color: '#123456' })
    ctx.settingsDirectoryForms.supplierOrderStatus.translations[ctx.directoryLanguage] = 'Changed'
    const payload = ctx.directoryPayload('supplierOrderStatus')
    assert.equal(payload.translations[locale], 'Changed')
    assert.equal(payload.translations[ctx.otherDirectoryLanguage], locale === 'ru' ? 'Shipped' : 'Отгружен')
    assert.equal(payload.name, 'Shipped')
    assert.equal(payload.color, '#123456')
  }
})

test('a new status needs only its main name and allows an optional translation', () => {
  const { ctx } = context()
  ctx.fillSettingsDirectoryForm('supplierOrderStatus', null)
  assert.equal(ctx.directoryFormHasName('supplierOrderStatus'), false)
  ctx.settingsDirectoryForms.supplierOrderStatus.translations.ru = 'Проверка'
  assert.equal(ctx.directoryFormHasName('supplierOrderStatus'), true)
  assert.deepEqual(ctx.directoryPayload('supplierOrderStatus').translations, { ru: 'Проверка', en: '' })
  ctx.settingsDirectoryForms.supplierOrderStatus.translations.en = 'Review'
  assert.deepEqual(ctx.directoryPayload('supplierOrderStatus').translations, { ru: 'Проверка', en: 'Review' })
})

test('an existing status without a translation gets its displayed name in the main field', () => {
  const { ctx } = context('en')
  ctx.fillSettingsDirectoryForm('supplierOrderStatus', { name: 'Проверка', translations: { ru: 'Проверка' } })
  assert.equal(ctx.settingsDirectoryForms.supplierOrderStatus.translations.en, 'Проверка')
  assert.equal(ctx.directoryFormHasName('supplierOrderStatus'), true)
})

test('departments use one primary name and preserve their optional translation', () => {
  for (const locale of ['ru', 'en']) {
    const { ctx } = context(locale)
    ctx.fillSettingsDirectoryForm('department', { name: 'Продажи', translations: { ru: 'Продажи', en: 'Sales' } })
    ctx.settingsDirectoryForms.department.translations[locale] = 'Updated'
    const payload = ctx.directoryPayload('department')
    assert.equal(payload.translations[locale], 'Updated')
    assert.equal(payload.translations[ctx.otherDirectoryLanguage], locale === 'ru' ? 'Sales' : 'Продажи')
    ctx.fillSettingsDirectoryForm('department', null)
    assert.equal(ctx.directoryFormHasName('department'), false)
    ctx.settingsDirectoryForms.department.translations[locale] = 'New department'
    assert.equal(ctx.directoryFormHasName('department'), true)
  }
})

test('status editor renders one main name and a collapsed optional translation in either language', async () => {
  function find(node) {
    if (node.type === 1 && node.props.some(p => p.type === 6 && p.name === 'class' && p.value?.content === 'directory-edit-grid')) return node.loc.source
    for (const child of node.children || []) { const found = find(child); if (found) return found }
  }
  const template = find(parseTemplate(descriptor.template.content))
  assert.ok(template)
  const render = new Function('Vue', compile(template, { mode: 'function', prefixIdentifiers: true }).code)(Vue)
  for (const type of ['supplierOrderStatus', 'department']) for (const locale of ['ru', 'en']) {
    const { ctx } = context(locale)
    const app = Vue.createSSRApp({
      data: () => ({ directory: { type, selectedId: '', isStatus: type !== 'department', isTranslated: type === 'department', hasColor: type !== 'department' }, settingsDirectoryForms: ctx.settingsDirectoryForms, directoryLanguage: ctx.directoryLanguage, otherDirectoryLanguage: ctx.otherDirectoryLanguage }),
      render,
      methods: { selectedSettingsDirectoryItem: () => null },
    })
    app.component('HelpHint', { render: () => null })
    app.config.globalProperties.$t = value => value
    const html = await renderToString(app)
    assert.equal((html.split('<details')[0].match(/type="text"/g) || []).length, 1)
    assert.match(html, /<summary>Add translation<\/summary>/)
    assert.doesNotMatch(html, /<details[^>]*\bopen\b/)
    assert.match(html, new RegExp(locale === 'ru' ? 'English name' : 'Russian name'))
  }
})
