<template>
  <div v-if="companyId && userId" ref="notebookRoot" class="personal-notebook">
    <div ref="menuRoot" class="notebook-launcher-wrap" @pointerenter="$event.pointerType === 'mouse' && (menuOpen = true)" @pointerleave="$event.pointerType === 'mouse' && (menuOpen = false)" @focusout="menuFocusOut" @keydown.esc.stop="menuOpen = false">
    <button type="button" class="notebook-launcher shadow-sm" :aria-expanded="menuOpen" aria-controls="notebook-kind-menu" aria-haspopup="menu" @click="menuOpen = !menuOpen" @keydown.down.prevent="menuOpen = true">
      <span class="notebook-icon"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><rect x="5" y="3" width="15" height="18" rx="2"/><path d="M9 3v18M3 7h4M3 12h4M3 17h4m9-10h-4m4 4h-4"/></svg></span>{{ $t('Notebook') }}
    </button>
      <div v-if="menuOpen" class="notebook-menu-shell">
        <div id="notebook-kind-menu" class="notebook-kind-menu shadow-sm" role="menu" :aria-label="$t('Notebook')">
          <button v-for="item in columns" :key="item.kind" type="button" role="menuitem" @click="openKind(item.kind)">{{ $t(item.title) }}</button>
        </div>
      </div>
    </div>
    <div v-if="isOpen" id="personal-notebook-panel" class="notebook-windows">
      <section v-for="column in columns.filter(item => item.kind === activeKind)" :key="column.kind" class="notebook-panel shadow" role="dialog" :aria-label="$t(column.title)" aria-modal="false" @keydown.esc.stop="closeWindow(column.kind)">
        <header class="d-flex align-items-center gap-2 border-bottom p-3">
          <div class="flex-grow-1"><strong>{{ $t(column.title) }} <HelpHint :caption="$t(column.title)" :content="$t(column.hint)" /></strong><small class="d-block text-muted">{{ $t('Your notes') }}</small></div>
          <button type="button" class="btn-close" :aria-label="$t('Close')" @click="closeWindow(column.kind)"></button>
        </header>
        <div class="notebook-content p-3">
          <div v-if="error" class="alert alert-warning py-2 small" role="alert">{{ error }}</div>
          <div v-if="loading && !notes.length" class="text-muted small">{{ $t('Loading...') }}</div>
          <div class="notebook-list" tabindex="0" :aria-label="$t(column.title)">
            <NotebookEditor class="mb-2" :draft="drafts[column.kind]" :disabled="busy" @save="save(column.kind)" @cancel="cancelDraft(column.kind)" />
            <div v-if="!column.items.length" class="small text-muted py-3 text-center">{{ $t('No notes yet.') }}</div>
            <article v-for="note in column.items" :key="note.id" class="note-card" :class="{'note-done':note.is_done}">
              <NotebookEditor v-if="edits[column.kind]?.id === note.id" :key="note.id" :draft="edits[column.kind]" :disabled="busy" @save="save(column.kind, true)" @cancel="cancelEdit(column.kind)" />
              <template v-else>
              <div class="note-reading">
                <button v-if="note.kind === 'note'" type="button" class="note-completion" role="checkbox" :aria-checked="note.is_done" :aria-label="$t(note.is_done ? 'Reopen note' : 'Done')" :title="$t(note.is_done ? 'Reopen note' : 'Done')" :disabled="busy" @click="complete(note)">
                  <span class="completion-ring" :class="{'is-checked':note.is_done}"><svg v-if="note.is_done" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12 4 4 10-10"/></svg></span>
                </button>
                <div class="note-reading-content">
              <strong v-if="note.title" class="d-block small" data-i18n-skip>{{ note.title }}</strong>
              <p class="note-body small mb-2" data-i18n-skip>{{ note.body }}</p>
              <div v-if="note.remind_at" class="small text-primary mb-2"><i class="bi bi-bell me-1" aria-hidden="true"></i>{{ formatDate(note.remind_at) }}</div>
                </div>
              </div>
              <div class="d-flex flex-wrap align-items-center gap-2">
                <button type="button" class="btn btn-sm btn-outline-primary" @click="copy(note)">{{ $t(copiedId === note.id ? 'Copied' : 'Copy') }}</button>
                <button type="button" class="btn btn-sm btn-light" :disabled="busy" @click="edit(note)">{{ $t('Edit') }}</button>
                <button type="button" class="btn btn-sm btn-link text-danger ms-auto p-0" :disabled="busy" :aria-label="$t('Delete note')" @click="remove(note)"><i class="bi bi-trash3" aria-hidden="true"></i></button>
              </div>
              </template>
            </article>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup>
import { askAction } from '../utils/confirmDelete';
import { confirmDelete } from '../utils/confirmDelete';
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import axios from '../axios';
import { accessState } from '../access';
import { t } from '../i18n';
import NotebookEditor from './NotebookEditor.vue';

const companyId = computed(() => accessState.user?.company_id);
const userId = computed(() => accessState.user?.id);
const scope = computed(() => `${userId.value || ''}:${companyId.value || ''}`);
const isOpen = ref(false), notes = ref([]), loading = ref(false), busy = ref(false), error = ref('');
const activeKind = ref('note'), menuOpen = ref(false), menuRoot = ref(null);
const notebookRoot = ref(null);
const edits = ref({note:null,snippet:null});
const drafts = ref({note:blankDraft('note'),snippet:blankDraft('snippet')}), copiedId = ref(null);
let refreshSequence = 0, reminderTimer, copyTimer, disposed = false;
const columns = computed(() => [
  {kind:'note',title:'Notes',hint:'Things to remember and follow up on',items:notes.value.filter(note=>note.kind==='note').sort((a,b)=>Number(a.is_done)-Number(b.is_done))},
  {kind:'snippet',title:'Reusable notes',hint:'Frequently used text, ready to copy',items:notes.value.filter(note=>note.kind==='snippet')},
]);
const changed = () => window.dispatchEvent(new Event('notifications-updated'));
function signature(draft) { return JSON.stringify([draft.id,draft.title,draft.body,draft.reminderEnabled,draft.reminderLocal]); }
function blankDraft(kind) { const draft = {id:null,kind,title:'',body:'',is_done:false,remind_at:null,reminderEnabled:false,reminderLocal:''}; draft.original = signature(draft); return draft; }
async function mayReplaceEditor(draft) { return !draft || draft.original === signature(draft) || await askAction(t('Discard unsaved note changes?')); }
function mayReplace(kind) { return mayReplaceEditor(drafts.value[kind]); }
async function cancelDraft(kind) { if (await mayReplace(kind)) drafts.value[kind] = blankDraft(kind); }
async function cancelEdit(kind) { if (await mayReplaceEditor(edits.value[kind])) edits.value[kind] = null; }
function fail(err) { error.value = Object.values(err.response?.data || {}).flat().join(' ') || t('Unable to save or load notes.'); }
function toLocal(iso) { if (!iso) return ''; const date = new Date(iso); return new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16); }
function formatDate(iso) { return new Date(iso).toLocaleString(accessState.user?.notification_language || 'ru', {dateStyle:'short',timeStyle:'short'}); }
function armReminder() {
  clearTimeout(reminderTimer);
  const next = notes.value.filter(note=>!note.is_done && note.remind_at && new Date(note.remind_at).getTime()>Date.now()).map(note=>new Date(note.remind_at).getTime()).sort((a,b)=>a-b)[0];
  if (next) reminderTimer = setTimeout(() => { changed(); armReminder(); }, Math.min(next-Date.now()+150,2147483647));
}
async function load() {
  if (!companyId.value || !userId.value) return;
  const current = scope.value, sequence = ++refreshSequence;
  loading.value = true;
  try { const {data} = await axios.get('/api/personal-notes/'); if (disposed || current !== scope.value || sequence !== refreshSequence) return; notes.value = data; armReminder(); }
  catch (err) { if (current === scope.value && !disposed) fail(err); }
  finally { if (current === scope.value && sequence === refreshSequence) loading.value = false; }
}
function reveal(kind = activeKind.value) { activeKind.value = kind; menuOpen.value = false; isOpen.value = true; window.dispatchEvent(new Event('work-notebook-open')); }
function closeWindow() { isOpen.value = false; }
function openKind(kind) { reveal(kind); load(); }
function menuFocusOut(event) { if (!event.currentTarget.contains(event.relatedTarget)) menuOpen.value = false; }
function menuOutside(event) {
  if (!menuRoot.value?.contains(event.target)) menuOpen.value = false;
  if (isOpen.value && notebookRoot.value && !notebookRoot.value.contains(event.target) && !event.target.closest?.('.delete-confirmation')) closeWindow();
}
async function edit(note) { if (!await mayReplaceEditor(edits.value[note.kind])) return; const draft = {...note,reminderEnabled:!!note.remind_at,reminderLocal:toLocal(note.remind_at)}; draft.original = signature(draft); edits.value[note.kind] = draft; error.value = ''; }
async function save(kind, existing = false) {
  const current = scope.value;
  const draft = existing ? edits.value[kind] : drafts.value[kind];
  busy.value = true; error.value = '';
  try {
    const payload = {kind,title:draft.title,body:draft.body,is_done:kind === 'snippet' || draft.reminderEnabled ? false : draft.is_done,
      remind_at:draft.reminderEnabled ? (draft.reminderLocal === toLocal(draft.remind_at) ? draft.remind_at : new Date(draft.reminderLocal).toISOString()) : null};
    if (draft.id) await axios.patch(`/api/personal-notes/${draft.id}/`,payload);
    else await axios.post('/api/personal-notes/',payload);
    if (current !== scope.value || disposed) return;
    if (existing) edits.value[kind] = null;
    else drafts.value[kind] = blankDraft(kind);
    await load(); changed();
  } catch (err) { if (current === scope.value) fail(err); }
  finally { if (current === scope.value) busy.value = false; }
}
async function complete(note) {
  if (edits.value[note.kind]?.id === note.id && !await mayReplaceEditor(edits.value[note.kind])) return;
  const current = scope.value;
  busy.value = true; error.value = '';
  try { await axios.patch(`/api/personal-notes/${note.id}/`,{is_done:!note.is_done}); if (current === scope.value && !disposed) { if (edits.value[note.kind]?.id === note.id) edits.value[note.kind] = null; await load(); changed(); } }
  catch (err) { if (current === scope.value) fail(err); }
  finally { if (current === scope.value) busy.value = false; }
}
async function remove(note) {
  if (!await confirmDelete(t('Delete this note?'))) return;
  const current = scope.value;
  busy.value = true; error.value = '';
  try { await axios.delete(`/api/personal-notes/${note.id}/`); if (current === scope.value && !disposed) { if (edits.value[note.kind]?.id === note.id) edits.value[note.kind] = null; await load(); changed(); } }
  catch (err) { if (current === scope.value) fail(err); }
  finally { if (current === scope.value) busy.value = false; }
}
async function copy(note) {
  error.value = '';
  try { await navigator.clipboard.writeText(note.body); copiedId.value = note.id; clearTimeout(copyTimer); copyTimer = setTimeout(()=>copiedId.value=null,2000); }
  catch { error.value = t('Unable to copy text. Select and copy it manually.'); }
}
async function openReminder(event) {
  if (event.detail?.company_id !== companyId.value) return;
  const current = scope.value;
  try { const {data} = await axios.get(`/api/personal-notes/${Number(event.detail.note_id)}/`); if (current !== scope.value || disposed) return; reveal(data.kind); edit(data); await load(); }
  catch (err) { if (current === scope.value) fail(err); }
}
function closeForChat() { isOpen.value = false; menuOpen.value = false; }
watch(scope, () => { refreshSequence++; clearTimeout(reminderTimer); notes.value = []; drafts.value = {note:blankDraft('note'),snippet:blankDraft('snippet')}; edits.value = {note:null,snippet:null}; menuOpen.value = false; isOpen.value = false; busy.value = false; error.value = ''; if (companyId.value && userId.value) load(); }, {immediate:true});
window.addEventListener('open-personal-note',openReminder);
window.addEventListener('company-chat-open',closeForChat);
window.addEventListener('pointerdown',menuOutside);
onBeforeUnmount(() => { disposed = true; clearTimeout(reminderTimer); clearTimeout(copyTimer); window.removeEventListener('open-personal-note',openReminder); window.removeEventListener('company-chat-open',closeForChat); window.removeEventListener('pointerdown',menuOutside); });
</script>

<style scoped>
.personal-notebook { position:fixed; right:28px; bottom:94px; z-index:1039; }
.notebook-launcher { display:flex; align-items:center; gap:9px; border:1px solid #dbe6f4; border-radius:28px; color:#35547e; padding:7px 16px 7px 7px; background:#fff; font-weight:600; }
.notebook-icon { display:grid; place-items:center; width:34px; height:34px; border-radius:50%; color:white; background:linear-gradient(135deg,#4387e5,#2163bd); }
.notebook-launcher-wrap { position:relative; }
.notebook-menu-shell { position:absolute; right:0; bottom:100%; padding-bottom:8px; z-index:2; }
.notebook-kind-menu { min-width:220px; padding:5px; background:#fff; border:1px solid #dce5f1; border-radius:12px; }
.notebook-kind-menu button { display:block; width:100%; border:0; background:transparent; color:#183b68; font-weight:600; padding:9px 12px; text-align:left; border-radius:8px; }
.notebook-kind-menu button:hover, .notebook-kind-menu button:focus-visible { background:#edf4ff; }
.notebook-windows { position:fixed; right:28px; bottom:154px; width:min(740px,calc(100vw - 56px)); height:min(660px,calc(100dvh - 190px)); display:flex; pointer-events:none; }
.notebook-panel { flex:1; min-width:0; min-height:0; display:flex; flex-direction:column; background:white; border:1px solid #dce5f1; border-radius:18px; overflow:hidden; pointer-events:auto; }
.notebook-panel header { background:linear-gradient(115deg,#f0f6ff,#fff); flex-shrink:0; }
.notebook-content { display:flex; flex-direction:column; flex:1; min-height:0; overflow:auto; }
.notebook-content > p, .notebook-content > .alert { flex-shrink:0; }
.notebook-list { flex:1; min-height:0; overflow-y:auto; overscroll-behavior:contain; padding-right:4px; }
.note-card { padding:10px; border:1px solid #e0e7ef; background:#fbfcff; border-radius:10px; margin-bottom:10px; overflow-wrap:anywhere; }
.note-body { white-space:pre-wrap; max-height:180px; overflow:auto; user-select:text; }
.note-reading { display:flex; align-items:flex-start; gap:8px; }
.note-reading-content { flex:1; min-width:0; }
.note-completion { display:grid; place-items:center; flex:0 0 30px; width:30px; height:30px; padding:0; border:0; background:transparent; border-radius:50%; }
.completion-ring { display:grid; place-items:center; width:22px; height:22px; border:2px solid #9aadc4; border-radius:50%; transition:background .15s,border-color .15s; }
.completion-ring.is-checked { background:#3372c5; border-color:#3372c5; color:#fff; }
.note-completion:hover:not(:disabled) .completion-ring { border-color:#3372c5; }
.note-completion:focus-visible { outline:2px solid #3372c5; outline-offset:2px; }
.note-completion:disabled { opacity:.5; }
.note-done { opacity:.6; }
.note-done .note-body { text-decoration:line-through; }
@media(max-width:575px) { .personal-notebook { right:16px; bottom:86px; } .notebook-windows { left:8px; right:8px; width:auto; bottom:146px; height:calc(100dvh - 165px); } }
</style>
