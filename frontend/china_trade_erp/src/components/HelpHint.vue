<template>
  <span v-if="article" class="help-hint d-inline-block ms-1" data-i18n-skip>
    <a ref="trigger" href="#system-help" role="button" class="btn btn-link text-secondary p-0 help-hint-button" :aria-label="label" :title="hoverText" :aria-expanded="shown" :aria-controls="shown ? popoverId : undefined" @click.prevent.stop="toggle" @keydown.space.prevent="toggle"><i class="bi bi-question-circle" aria-hidden="true"></i></a>
    <Teleport to="body">
      <aside v-if="shown" :id="popoverId" ref="popover" class="help-popover shadow border rounded bg-white p-3 small" :style="position" role="dialog" :aria-label="label" data-i18n-skip @pointerdown.stop @keydown.esc.stop.prevent="closeHint">
        <div class="d-flex align-items-start gap-2"><strong class="flex-grow-1">{{ label }}</strong><button type="button" class="btn-close" :aria-label="helpText('Закрыть', 'Close')" @click="closeHint" /></div>
        <p class="my-2" style="white-space: pre-line">{{ summary }}</p>
        <a v-if="!hint && !status && !content" href="#system-help" class="small" @click.prevent="more">{{ helpText('Подробнее', 'Read more') }}</a>
      </aside>
    </Teleport>
  </span>
</template>
<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { allowedArticles, fieldHints, helpText, openHelp } from '../help'
import { systemStatusHelp } from '../utils/statusHelp'
const props = defineProps({ caption: { type: String, default: '' }, content: { type: String, default: '' }, detail: { type: String, default: '' }, topic: { type: String, default: '' }, hint: { type: String, default: '' }, status: { type: Object, default: null }, kind: { type: String, default: '' } })
const article = computed(() => props.content ? { title: props.caption, body: props.content } : props.status ? systemStatusHelp(props.status, props.kind) : props.hint ? fieldHints[props.hint] : allowedArticles().find(a => a.id === props.topic))
const label = computed(() => article.value ? (props.content ? props.caption : helpText(article.value.title, article.value.titleEn)) : '')
const baseSummary = computed(() => props.content || (article.value ? (props.hint || props.status ? helpText(article.value.body, article.value.bodyEn) : helpText(article.value.body, article.value.bodyEn).split(/(?<=[.!?])\s/).slice(0, 2).join(' ')) : ''))
const summary = computed(() => [baseSummary.value, props.detail].filter(Boolean).join('\n'))
const hoverText = computed(() => {
  const first = summary.value.split(/(?<=[.!?])\s|\n/)[0] || label.value
  return first.length > 145 ? first.slice(0, 142).replace(/\s+\S*$/, '') + '…' : first
})
const shown = ref(false), trigger = ref(null), popover = ref(null), position = ref({})
const popoverId = `help-hint-${Math.random().toString(36).slice(2)}`
function hide() { shown.value = false }
function closeHint() { hide(); trigger.value?.focus() }
async function toggle() {
  shown.value = !shown.value
  if (!shown.value) return
  const rect = trigger.value.getBoundingClientRect()
  const width = Math.min(340, window.innerWidth - 24)
  position.value = { width: `${width}px`, left: `${Math.max(12, Math.min(rect.left, window.innerWidth - width - 12))}px`, top: `${rect.bottom + 8}px` }
  await nextTick()
  if (!shown.value) return
  const height = popover.value?.getBoundingClientRect().height || 0
  const above = rect.top - height - 8
  const top = rect.bottom + height + 20 <= window.innerHeight ? rect.bottom + 8
    : above >= 12 ? above : window.innerHeight - height - 12
  position.value.top = `${Math.max(12, top)}px`
  await nextTick()
  popover.value?.querySelector('button')?.focus({ preventScroll: true })
}
function more() { hide(); trigger.value?.focus(); openHelp(props.topic) }
function outside(event) { if (!trigger.value?.contains(event.target) && !popover.value?.contains(event.target)) hide() }
function onScroll(event) {
  if (!popover.value?.contains(event.target)) hide()
}
watch(shown, value => {
  if (value) { document.addEventListener('pointerdown', outside); window.addEventListener('resize', hide); window.addEventListener('scroll', onScroll, true) }
  else { document.removeEventListener('pointerdown', outside); window.removeEventListener('resize', hide); window.removeEventListener('scroll', onScroll, true) }
})
onBeforeUnmount(() => { document.removeEventListener('pointerdown', outside); window.removeEventListener('resize', hide); window.removeEventListener('scroll', onScroll, true) })
</script>
<style scoped>
.help-hint-button { font-size: .85rem; line-height: 1.5; vertical-align: baseline; }
.help-hint-button:focus-visible { outline: 2px solid var(--bs-primary); outline-offset: 3px; }
.help-popover { position: fixed; z-index: 2250; font-size: .8125rem; line-height: 1.6; max-height: calc(100dvh - 24px); overflow: auto; overscroll-behavior: contain; overflow-wrap: anywhere; }
</style>
