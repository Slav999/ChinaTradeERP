<template>
  <section class="support-panel small" data-i18n-skip :aria-label="txt('Поддержка', 'Support')">
    <div v-if="error" class="alert alert-warning py-2 mb-0" role="alert">{{ error }} <button class="btn btn-link btn-sm p-0" type="button" @click="load()">{{ txt('Повторить загрузку', 'Reload') }}</button></div>
    <p v-if="loading" class="p-3" role="status">{{ txt('Загрузка…', 'Loading…') }}</p>
    <template v-else-if="allowed">
      <small class="px-2 pt-1 text-muted">{{ txt('Чат видят владелец и администраторы компании.', 'Visible to the company owner and administrators.') }}</small>
      <div class="quick p-2 border-bottom">
        <button v-for="q in questions" :key="q.slug" :disabled="asking || sending" class="btn btn-sm btn-outline-secondary rounded-pill" type="button" @click="ask(q)">{{ txt(q.title,q.title_en) }}</button>
      </div>
      <div ref="history" @scroll="markRead" class="support-history p-2" role="log" aria-live="polite" :aria-label="txt('Переписка','Conversation')">
        <button v-if="before" type="button" class="btn btn-sm btn-link" :disabled="historyLoading" @click="loadOlder">{{ txt('Предыдущие сообщения', 'Older messages') }}</button>
        <div v-if="!thread.length" class="bubble">{{ txt('Выберите вопрос для автоответа или напишите в поддержку.','Choose a quick answer or message support.') }}</div>
        <template v-for="m in thread" :key="m.id">
          <p v-if="m.closed_request" class="small text-center text-secondary mx-auto my-3 px-2">
            {{ txt(m.body, `Request #${m.closed_request} closed. If you need more help, write here.`) }}
          </p>
          <article v-else class="bubble" :class="{mine: !m.is_reply}">
          <strong>{{ m.bot ? txt('Автоответ','Auto reply') : m.is_reply ? txt('Поддержка','Support') : txt('Ваша компания','Your company') }}</strong>
          <time>{{ new Date(m.created_at).toLocaleTimeString(locale,{hour:'2-digit',minute:'2-digit'}) }}</time>
          <div class="support-body">{{ m.body }}</div>
          <button v-if="m.screenshot" type="button" class="btn btn-link p-0 btn-sm" @click="downloadImage(m.id)">{{ txt('Скачать скриншот','Download screenshot') }}</button>
          <small v-if="m.id === accepted" role="status">{{ txt('Вопрос принят. Поддержка ответит в этом чате.','Question received. Support will reply here.') }}</small>
          </article>
        </template>
      </div>
      <form class="p-2 border-top" @submit.prevent="send">
        <div v-if="sendError" class="text-danger mb-2" role="alert">{{ sendError }}</div>
        <button v-if="ai && !attachment" class="btn btn-link btn-sm p-0 mb-1" type="button" :disabled="!body.trim() || asking || sending || body.length>1000" @click="askAssistant">{{txt('Спросить ИИ по справке','Ask AI about the guide')}}</button>
        <div v-if="attachment"  class="d-flex align-items-center"><span class="text-truncate">{{ attachment.name }}</span>
          <button class="btn-close ms-auto" :disabled="sending" type="button" :aria-label="txt('Убрать','Remove')" @click="clearFile(); supportDraft.requestId = null"></button>
        </div>
        <div class="d-flex gap-2 align-items-center">
          <input hidden type="file" ref="picker" accept="image/jpeg,image/png" @change="chooseFile" />
          <button class="btn btn-outline-secondary rounded-circle" type="button" :title="txt('Скриншот PNG или JPEG до 3 МБ','PNG or JPEG screenshot up to 3 MB')" :disabled="sending" @click="picker.click()"><i class="bi bi-paperclip"></i></button>
          <textarea :id="inputId" v-model="body" class="form-control form-control-sm" rows="2" maxlength="4000" required :disabled="sending" :aria-label="txt('Ваш вопрос','Your question')" :placeholder="txt('Написать в поддержку…','Message support…')" @keydown.enter.exact="sendEnter" />
          <button class="btn btn-primary rounded-circle" :aria-label="txt('Отправить','Send')" :disabled="sending || !body.trim()"><i class="bi bi-send" /></button>
        </div>
      </form>
    </template>
  </section>
</template>
<script setup>
import { nextTick, computed, onBeforeUnmount, ref, watch } from 'vue'
import axios from '../axios'
import { accessState } from '../access'
import { languageState } from '../i18n'
import { helpText as txt, supportDraft } from '../help'
const inputId = `support-${Math.random().toString(36).slice(2)}`
const locale = computed(() => languageState.locale)
const picker = ref(null), attachment = computed({ get: () => supportDraft.attachment, set: file => { supportDraft.attachment = file } })
function clearFile() {
  attachment.value = null
  if (picker.value) picker.value.value = ''
}
function chooseFile(e) {
  const file = e.target.files?.[0]
  if (!file) return
  supportDraft.requestId = null
  sendError.value = ''
  if (!['image/png','image/jpeg'].includes(file.type) || file.size > 3145728) {
    clearFile()
    sendError.value = txt('Выберите PNG или JPEG до 3 МБ.', 'Choose a PNG or JPEG up to 3 MB.')
    return
  }
  attachment.value = file
}
async function downloadImage(id) {
  const version = generation
  try {
    const {data} = await axios.get('/api/help/support/'+id+'/screenshot/', {responseType:'blob'})
    if (version !== generation) return
    const link = document.createElement('a')
    link.href = URL.createObjectURL(data)
    link.download = 'support-'+id+'.jpg'
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 1000)
  } catch {
    if (version === generation) sendError.value = txt('Не удалось скачать файл.', 'Download failed.')
  }
}
const ai = ref(false)
async function askAssistant(){
  const version=generation
  asking.value=true
  try{
    await axios.post('/api/help/assistant/',{request_id:crypto.randomUUID(),body:body.value.trim(),locale:locale.value})
    if(version!==generation)return
    await load(true);bottom()
    sendError.value=''
  }catch{
    if(version===generation)sendError.value=txt('ИИ недоступен. Отправьте вопрос специалисту.','AI unavailable. Send your question to support.')
  }finally{if(version===generation)asking.value=false}
}
const questions = ref([]), asking = ref(false)
const emit = defineEmits(['updated'])
const history = ref(null), accepted = ref(null)
const thread = computed(() => messages.value)
let readId = 0
async function markRead() {
  const el = history.value, id = messages.value.at(-1)?.id, version = generation
  if (!el || document.hidden || !id || id <= readId || el.scrollHeight - el.scrollTop - el.clientHeight > 48) return
  readId = id
  try {
    await axios.post('/api/help/summary/', {id})
    if (version === generation) emit('updated')
  } catch { if (version === generation && readId === id) readId = 0 }
}
function bottom() {
  nextTick(() => {
    if (history.value) { history.value.scrollTop = history.value.scrollHeight; markRead() }
  })
}
async function ask(q) {
  if (!allowed.value || asking.value || sending.value) return
  const version = generation
  asking.value = true; sendError.value = ''
  try {
    await axios.post('/api/help/quick/', {slug:q.slug, locale:locale.value, request_id:crypto.randomUUID()})
    if (version !== generation) return
    await load(true)
    if (version === generation) bottom()
  } catch {
    if (version === generation) sendError.value = txt('Не удалось получить ответ. Попробуйте позже.', 'Could not load the answer. Try again later.')
  } finally { if (version === generation) asking.value = false }
}
function sendEnter(event) {
  if (!event.isComposing) { event.preventDefault(); send() }
}
const allowed = ref(false), loading = ref(true), historyLoading = ref(false)
const sending = computed({ get: () => supportDraft.sending, set: value => { supportDraft.sending = value } })
const body = computed({ get: () => supportDraft.body, set: value => { supportDraft.body = value } })
const error = ref(''), sendError = ref(''), messages = ref([]), before = ref(null)
let generation = 0
const identity = computed(() => `${accessState.user?.id || ''}:${accessState.user?.company_id || ''}`)
const accessSignature = computed(() => JSON.stringify([identity.value, accessState.user?.is_company_admin, accessState.user?.is_company_owner, [...(accessState.user?.permissions || [])].sort()]))
async function load(poll = false) {
  const version = generation
  try {
    if (!poll) {
      const { data } = await axios.get('/api/help/progress/')
      if (version !== generation) return
      allowed.value = data.can_contact_support
      ai.value = !!data.assistant_enabled
      if (!allowed.value) messages.value = []
      else axios.get('/api/help/quick/').then(({data}) => {
        if (version === generation) questions.value = data
      }).catch(() => {})
    }
    if (allowed.value) {
      const { data } = await axios.get('/api/help/support/')
      if (version !== generation) return
      const merged = new Map((poll ? messages.value : []).map(m => [m.id, m]))
      for (const m of data.results) merged.set(m.id, m)
      messages.value = [...merged.values()].sort((a, b) => a.id - b.id)
      if (!poll) before.value = data.before
      if (accepted.value && data.results.some(m => m.id > accepted.value && m.is_reply && !m.bot)) accepted.value = null
      const el = history.value
      if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 48) bottom()
    }
    error.value = ''
  } catch (e) {
    if (version !== generation) return
    if (e.response?.status === 403) { allowed.value = false; messages.value = [] }
    error.value = txt('Не удалось загрузить поддержку.', 'Unable to load support.')
  } finally { if (version === generation) { loading.value = false; if (!poll && allowed.value) nextTick(bottom) } }
}
async function loadOlder() {
  const version = generation
  const oldHeight = history.value?.scrollHeight || 0
  historyLoading.value = true
  try {
    const { data } = await axios.get('/api/help/support/', { params: { before: before.value } })
    if (version !== generation) return
    const merged = new Map([...data.results, ...messages.value].map(m => [m.id, m]))
    messages.value = [...merged.values()].sort((a, b) => a.id - b.id)
    before.value = data.before
    await nextTick()
    if (history.value && version === generation) history.value.scrollTop += history.value.scrollHeight - oldHeight
  } catch { if (version === generation) error.value = txt('Не удалось загрузить историю.', 'Unable to load history.') }
  finally { if (version === generation) historyLoading.value = false }
}
async function send() {
  if (sending.value || !allowed.value || !body.value.trim()) return
  const version = generation, senderIdentity = identity.value, text = body.value.trim()
  if (!supportDraft.requestId || supportDraft.requestBody !== text) { supportDraft.requestId = crypto.randomUUID(); supportDraft.requestBody = text }
  sending.value = true; sendError.value = ''
  try {
    let payload = {body:text, request_id:supportDraft.requestId}
    if (attachment.value) {
      const form = new FormData()
      for (const [key,value] of Object.entries(payload)) form.append(key,value)
      form.append('screenshot', attachment.value)
      payload = form
    }
    const { data } = await axios.post('/api/help/support/', payload,
      attachment.value ? {headers:{'Content-Type':'multipart/form-data'}} : undefined)
    if (senderIdentity !== identity.value) return
    body.value = ''; supportDraft.requestId = null; clearFile()
    if (version !== generation) return
    if (!messages.value.some(m => m.id === data.id)) messages.value.push(data)
    messages.value.sort((a, b) => a.id - b.id)
    accepted.value = data.id
    emit("updated")
    bottom()
  } catch (e) {
    if (version === generation && e.response?.status === 400 && attachment.value)
      sendError.value = txt('Проверьте скриншот. Максимум 12 Мп и 3 МБ.', 'Check screenshot. Maximum 12 MP and 3 MB.')
    else if (version === generation) sendError.value = e.response?.status === 429
      ? txt('Можно отправить 10 сообщений в час. Попробуйте позже.', 'You can send 10 messages per hour. Try again later.')
      : txt('Не удалось отправить. Текст остался — попробуйте ещё раз.', 'Could not send. Your text is still here — try again.')
  } finally { if (senderIdentity === identity.value) sending.value = false }
}
watch(accessSignature, () => {
  readId = 0; questions.value = []; asking.value = false; accepted.value = null
  generation++; allowed.value = false; messages.value = []; before.value = null
  error.value = ''; sendError.value = ''; loading.value = true; historyLoading.value = false
  if (accessState.user?.company_id) load()
  else loading.value = false
}, { immediate: true })
function refresh() { if (allowed.value) load(true) }
defineExpose({ refresh })
document.addEventListener('visibilitychange', markRead)
onBeforeUnmount(() => { generation++; document.removeEventListener('visibilitychange', markRead) })
</script>
<style scoped>
.support-panel { display:flex; flex-direction:column; min-height:0; flex:1; }
.quick { display:flex; flex-wrap:wrap; gap:5px; overflow:auto; max-height:35%; flex-shrink:0; }
.quick button { font-size:.76rem; padding:3px 9px; }
.support-history { flex:1; min-height:0; overflow:auto; background:#f4f7fb; }
.bubble { width:fit-content; max-width:90%; background:white; padding:8px 12px; border-radius:14px 14px 14px 3px; margin:6px 0; overflow-wrap:anywhere; }
.mine { margin-left:auto; background:#dcecff; border-radius:14px 14px 3px 14px; }
time { margin-left:8px; color:#536879; }
textarea { resize:none; }
form button.rounded-circle { width:38px; height:38px; flex-shrink:0; }
@media(max-height:480px){.quick {flex-wrap:nowrap;max-height:none}.quick button{white-space:nowrap}textarea{height:34px}}
.support-body { white-space: pre-wrap; overflow-wrap: anywhere; }
time { font-size: .75rem; }
</style>
