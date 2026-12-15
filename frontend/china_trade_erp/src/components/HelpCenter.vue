<template>
  <Teleport to="body">
    <div v-if="helpState.open" class="help-overlay modal" @click.self="close" @pointerdown.stop data-i18n-skip>
      <section ref="dialog" class="help-dialog modal-content shadow" role="dialog" aria-modal="true" aria-labelledby="help-title" tabindex="-1" @keydown="onKey">
        <header class="modal-header">
          <h2 id="help-title" class="modal-title fs-5">{{ txt('Помощь по системе', 'System help') }}</h2>
          <button type="button" class="btn-close" :aria-label="txt('Закрыть', 'Close')" @click="close" />
        </header>
        <div ref="scrollBody" class="modal-body overflow-auto" @scroll="rememberScroll">
            <div class="accordion help-groups">
              <section v-for="group in groups" :key="group.id" class="accordion-item">
                <h3 class="accordion-header">
                  <button :id="`help-group-${group.id}`" type="button" class="accordion-button help-group-button" :class="{ collapsed: helpMemory.group !== group.id }" :aria-expanded="helpMemory.group === group.id" :aria-controls="`help-group-body-${group.id}`" @click="toggleGroup(group.id)">{{ txt(group.title, group.titleEn) }}</button>
                </h3>
                <div v-if="helpMemory.group === group.id" :id="`help-group-body-${group.id}`" class="accordion-body help-group-body" role="region" :aria-labelledby="`help-group-${group.id}`">
                  <div class="accordion help-questions">
                    <article v-for="a in group.articles" :key="a.id" class="accordion-item">
                      <h4 class="accordion-header">
                        <button :id="`help-question-${a.id}`" type="button" class="accordion-button" :class="{ collapsed: selected?.id !== a.id }" :aria-expanded="selected?.id === a.id" :aria-controls="`help-answer-${a.id}`" @click="select(a.id)">{{ title(a) }}</button>
                      </h4>
                      <div v-if="selected?.id === a.id" :id="`help-answer-${a.id}`" class="accordion-body" role="region" :aria-labelledby="`help-question-${a.id}`"><HelpAnswer :articles="articles" :article="a" @topic="jumpToTopic" /></div>
                    </article>
                  </div>
                </div>
              </section>
            </div>
            <p v-if="canSupport" class="small text-muted mt-3 mb-0">
              {{ txt('Не нашли ответ, нужны особые условия или доработка?', 'No answer, or need custom terms or a feature?') }}
              <a href="#support-chat" @click.prevent="contactSupport">{{ txt('Напишите нам в чат поддержки.', 'Contact us in support chat.') }}</a>
            </p>
        </div>
      </section>
    </div>
    <aside v-if="reminderVisible && !helpState.open && !blocked()" class="help-reminder border rounded shadow-sm bg-white p-3 small" role="status" data-i18n-skip>
      <p class="mb-2">{{ txt('Нужна подсказка? Нажмите на логотип — там справка.', 'Need help? Click the logo to open the guide.') }}</p>
      <div class="d-flex gap-3 flex-wrap">
        <button type="button" class="btn btn-link btn-sm p-0" @click="openHelp('start')">{{ txt('Посмотреть', 'Show me') }}</button>
        <button type="button" class="btn btn-link btn-sm text-secondary p-0" @click="reminderVisible = false">{{ txt('Позже', 'Later') }}</button>
        <button type="button" class="btn btn-link btn-sm text-secondary p-0" @click="dismiss">{{ txt('Больше не показывать', 'Do not show again') }}</button>
      </div>
    </aside>
  </Teleport>
</template>
<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import axios from '../axios'
import { accessState } from '../access'
import { allowedArticles, currentHelpTopic, helpState, helpMemory, helpGroups, helpGroupForTopic, helpText as txt, openHelp } from '../help'
import HelpAnswer from './HelpAnswer.vue'
const route = useRoute(), dialog = ref(null), scrollBody = ref(null)
const reminderVisible = ref(false), due = ref(false)
const collapsed = computed({ get: () => helpMemory.collapsed, set: value => { helpMemory.collapsed = value } })
const canSupport = computed(() => Boolean(accessState.user?.is_company_admin || accessState.user?.is_company_owner))
const published = ref(null)
const articles = computed(() => {
  const builtIn = allowedArticles()
  if (!published.value) return builtIn
  const byId = new Map(published.value.map(row => [row.id,row]))
  const extra = published.value.filter(row => !helpGroupForTopic(row.id))
  return [...builtIn.filter(row => byId.has(row.id)), ...extra].map(row => {
    const item = byId.get(row.id)
    return {...row, title:item.title, titleEn:item.title_en, body:item.body, bodyEn:item.body_en}
  })
})
function refreshArticles(version) {
  axios.get('/api/help/articles/').then(({data}) => {
    if (version === generation && Array.isArray(data)) published.value = data
  }).catch(() => { /* Local help is available when offline. */ })
}
const title = a => { const value = txt(a.title, a.titleEn); return value.endsWith('?') ? value : `${value}?` }
const groups = computed(() => helpGroups.map(group => ({ ...group, articles: [...group.topics.map(id => articles.value.find(a => a.id === id)).filter(Boolean), ...articles.value.filter(a => !helpGroupForTopic(a.id) && a.section === group.id)] })).filter(group => group.articles.length))
const selected = computed(() => collapsed.value ? undefined : articles.value.find(a => a.id === helpState.topic) || articles.value[0])
const identity = computed(() => `${accessState.user?.id || ''}:${accessState.user?.company_id || ''}`)
const editing = () => /\/(new|\d+)\/?$/.test(route.path)
const blocked = () => route.meta.hideNav || editing() || !!document.querySelector('.modal.show:not(.help-dialog), .modal-backdrop.show, [role="dialog"]:not(.help-dialog), .company-chat .chat-panel, .payment-panel')
let generation = 0, savedFocus, savedOverflow, timer, busy = false, disposed = false
async function select(id, forceOpen = false) {
  if (!articles.value.some(a => a.id === id)) return
  const wasOpen = !forceOpen && selected.value?.id === id
  helpState.topic = id; collapsed.value = wasOpen
  helpMemory.group = helpGroupForTopic(id) || articles.value.find(a => a.id === id)?.section
  await nextTick()
  document.getElementById?.(`help-question-${id}`)?.scrollIntoView({ block: 'nearest' })
}
async function jumpToTopic(id) { await select(id, true) }
async function toggleGroup(id) {
  if (helpMemory.group === id) { helpMemory.group = ''; return }
  helpMemory.group = id
  collapsed.value = true
  await nextTick()
  document.getElementById?.(`help-group-${id}`)?.scrollIntoView({ block: 'nearest' })
}
function rememberScroll() { if (scrollBody.value) helpMemory.scrollTop = scrollBody.value.scrollTop }
function close() { helpMemory.closedAt = Date.now(); rememberScroll(); helpState.open = false }
async function contactSupport() {
  if (!canSupport.value) return
  close()
  await nextTick()
  window.dispatchEvent(new CustomEvent('chat-open-support'))
}
function onKey(event) {
  if (event.key === 'Escape') { event.stopPropagation(); close() }
  if (event.key !== 'Tab') return
  const items = [...dialog.value.querySelectorAll('button:not(:disabled), input, textarea, a[href], [tabindex="0"]')].filter(el => el.getClientRects().length)
  const first = items[0], last = items.at(-1)
  if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.value)) { event.preventDefault(); last?.focus() }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
}
watch(() => helpState.open, async value => {
  if (value) {
    const restore = helpMemory.visited && !helpMemory.explicitTopic
    const savedScroll = helpMemory.scrollTop
    if (!restore) collapsed.value = false
    if (!articles.value.some(a => a.id === helpState.topic)) helpState.topic = currentHelpTopic(route.path)
    if (!restore) helpMemory.group = helpGroupForTopic(selected.value?.id)
    helpMemory.visited = true; helpMemory.explicitTopic = false
    savedFocus = document.activeElement; savedOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'; reminderVisible.value = false; due.value = false
    const version = generation
    refreshArticles(version)
    axios.post('/api/help/progress/', { action: 'opened' }).catch(() => { /* Help remains available offline. */ })
    await nextTick()
    if (version === generation && helpState.open) {
      dialog.value?.focus({ preventScroll: true })
      if (restore && scrollBody.value) scrollBody.value.scrollTop = savedScroll
      else if (selected.value) document.getElementById?.(`help-question-${selected.value.id}`)?.scrollIntoView({ block: 'nearest' })
    }
  } else {
    document.body.style.overflow = savedOverflow ?? ''
    if (savedFocus?.isConnected) savedFocus.focus()
  }
})
watch(identity, async () => {
  published.value = null
  generation++; const version = generation
  helpState.open = false; reminderVisible.value = false; due.value = false; busy = false
  if (!accessState.user?.company_id) return
  try {
    const { data } = await axios.get('/api/help/progress/')
    if (!disposed && version === generation) due.value = data.reminder_due
  } catch { /* Reminder failure must not block work. */ }
}, { immediate: true })
async function maybeRemind() {
  if (!due.value || busy || helpState.open || blocked() || document.hidden) return
  const active = document.activeElement
  if (active?.matches('input, textarea, select, [contenteditable="true"]')) return
  busy = true; const version = generation
  try {
    const { data } = await axios.post('/api/help/progress/', { action: 'shown' })
    if (!disposed && version === generation) { due.value = false; reminderVisible.value = data.accepted && !helpState.open }
  } catch { /* Retry on the next quiet interval. */ }
  finally { if (version === generation) busy = false }
}
async function dismiss() {
  const version = generation
  try {
    await axios.post('/api/help/progress/', { action: 'dismiss' })
    if (version === generation) { reminderVisible.value = false; due.value = false }
  } catch { /* Keep the control available so dismissal can be retried. */ }
}
timer = setInterval(maybeRemind, 15000)
onBeforeUnmount(() => {
  disposed = true
  generation++
  clearInterval(timer)
  if (helpState.open) document.body.style.overflow = savedOverflow ?? ''
  helpMemory.visited = false
  helpState.topic = ''
  helpState.open = false
})
</script>
<style scoped>
.help-overlay { position: fixed; inset: 0; z-index: 2200; background: #0006; display: flex; align-items: center; justify-content: center; padding: 1rem; }
.help-dialog { width: min(960px, 100%); max-height: 90dvh; }
.help-dialog .modal-body { min-height: 0; }
.help-reminder { position: fixed; top: 92px; left: 1rem; z-index: 1040; width: min(350px, calc(100vw - 2rem)); }
.help-questions .accordion-button { font-size: .875rem; padding: .85rem 1rem; }
.help-group-button { font-size: .95rem; font-weight: 600; padding: .95rem 1rem; }
.help-group-body { padding: .7rem; background: #f8f9fa; }
@media (max-width: 767px) { .help-overlay { padding: .5rem; } .help-dialog { max-height: 95dvh; } }
</style>
