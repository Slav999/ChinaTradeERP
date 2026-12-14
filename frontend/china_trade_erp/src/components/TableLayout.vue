<template>
  <div class="table-layout">
    <Teleport v-if="desktop && mounted" :to="toolbarId ? '#' + toolbarId : 'body'" :disabled="!toolbarId">
      <div ref="settingsRoot" class="table-layout-settings d-inline-block position-relative">
        <button type="button" class="btn btn-outline-secondary table-columns-toggle" :class="{'btn-sm':compact}" :disabled="!ready" :title="$t('Table columns')" :aria-label="$t('Table columns')" :aria-expanded="settingsOpen" @click="settingsOpen = !settingsOpen"><i class="bi bi-gear" aria-hidden="true"></i></button>
        <div v-if="settingsOpen" class="table-layout-menu shadow" @keydown.esc.stop="settingsOpen = false">
          <strong class="d-block mb-1">{{ $t('Table columns') }} <HelpHint :caption="$t('Table columns')" :content="$t('Drag column headers to reorder them')" /></strong>
          <div class="table-layout-options">
            <label v-for="column in selectable" :key="column.key" class="d-flex align-items-center gap-2 py-1">
              <input type="checkbox" class="form-check-input mt-0 flex-shrink-0" :checked="!layout.hidden.includes(column.key)" :disabled="column.key === 'actions' || (!layout.hidden.includes(column.key) && visible.length === 1)" @change="toggleColumn(column.key)">
              <span class="flex-grow-1">{{ $t(column.label) }}</span>
            </label>
          </div>
          <small v-if="error" class="d-block text-danger mt-2" role="alert">{{ $t(error) }}</small>
          <button v-if="error" type="button" class="btn btn-link btn-sm p-0" @click="retry">{{ $t('Retry') }}</button>
        </div>
      </div>
    </Teleport>
    <div v-if="error && !settingsOpen" class="small text-danger mb-2" role="alert">{{ $t(error) }} <button class="btn btn-link btn-sm p-0" @click="retry">{{ $t('Retry') }}</button></div>
    <div v-if="desktop || !$slots.mobile" class="table-responsive"><slot :columns="visible" :desktop="desktop" :columns-ready="ready" :shift-column="shiftColumn" :drag-start="dragStart" :drop="drop" :drag-end="dragEnd" /></div>
    <div v-else class="mobile-record-list"><slot name="mobile" /></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import axios from '../axios';
import { accessState } from '../access';
import { moveColumn, normalizeLayout, shiftVisibleColumn, visibleColumns } from '../utils/tableLayout';

const props = defineProps({ tableKey: {type:String,required:true}, definitions: {type:Array,required:true}, toolbarId: {type:String,default:''}, compact:{type:Boolean,default:false} });
const desktop = ref(window.matchMedia('(min-width: 768px)').matches);
const mounted = ref(false);
const layout = ref(normalizeLayout(props.definitions)), ready = ref(false), settingsOpen = ref(false), settingsRoot = ref(null), error = ref(''), saving = ref(false);
const owner = computed(() => accessState.user?.id);
const visible = computed(() => visibleColumns(props.definitions, normalizeLayout(props.definitions, layout.value), desktop.value));
const selectable = computed(() => normalizeLayout(props.definitions, layout.value).order.map(key => props.definitions.find(column => column.key === key)).filter(column => column && column.key !== 'actions' && column.available !== false));
let generation = 0, latestSave = 0, dragged = null, pendingSave = Promise.resolve(), media;
async function load() {
  const token = ++generation, userId = owner.value;
  ready.value = false; saving.value = false; error.value = ''; settingsOpen.value = false;
  layout.value = normalizeLayout(props.definitions);
  if (!userId) return;
  try {
    const {data} = await axios.get(`/api/auth/table-preferences/${props.tableKey}/`);
    if (token === generation) layout.value = normalizeLayout(props.definitions, data);
  } catch { if (token === generation) error.value = 'Unable to load table settings.'; }
  finally { if (token === generation) ready.value = true; }
}
function persist() {
  const token = generation, userId = owner.value, tableKey = props.tableKey;
  const revision = ++latestSave;
  const payload = normalizeLayout(props.definitions, layout.value);
  saving.value = true; error.value = '';
  pendingSave = pendingSave.then(async () => {
    if (owner.value !== userId) return;
    try {
      await axios.put(`/api/auth/table-preferences/${tableKey}/`, payload);
      if (token === generation && revision === latestSave) error.value = '';
    } catch { if (token === generation && revision === latestSave) error.value = 'Unable to save table settings.'; }
  }).finally(() => { if (token === generation && revision === latestSave) saving.value = false; });
}
function retry() { if (error.value === 'Unable to load table settings.') load(); else persist(); }
function toggleColumn(key) {
  if (key === 'actions') return;
  const hidden = new Set(layout.value.hidden);
  if (hidden.has(key)) hidden.delete(key); else { if (visible.value.length <= 1) return; hidden.add(key); }
  layout.value = {...layout.value, hidden:[...hidden]}; persist();
}
function shiftColumn(key, direction) {
  if (!desktop.value || !ready.value) return;
  const next = shiftVisibleColumn(props.definitions, layout.value, key, direction);
  if (next !== layout.value) { layout.value = next; persist(); }
}
function dragStart(event, key) { if (!desktop.value || key === 'actions') { event.preventDefault(); return; } dragged = key; event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData('text/plain', key); }
function drop(key) { if (desktop.value && dragged && dragged !== key) { layout.value = moveColumn(layout.value, dragged, key); persist(); } dragged = null; }
function dragEnd() { dragged = null; }
function outside(event) { if (!settingsRoot.value?.contains(event.target)) settingsOpen.value = false; }
function resize(event) { desktop.value = event.matches; settingsOpen.value = false; }
watch(() => [owner.value, props.tableKey], load, {immediate:true});
onMounted(() => { mounted.value = true; media = window.matchMedia('(min-width: 768px)'); media.addEventListener('change', resize); document.addEventListener('pointerdown', outside); });
onBeforeUnmount(() => { generation++; media?.removeEventListener('change', resize); document.removeEventListener('pointerdown', outside); });
</script>

<style scoped>
.table-columns-toggle { min-width:31px; }
.mobile-record-list { display:grid; gap:12px; }
.table-layout-menu { position:absolute; right:0; top:calc(100% + 6px); z-index:1050; width:310px; max-width:calc(100vw - 32px); padding:16px; border:1px solid #dbe5f1; border-radius:12px; background:var(--bs-body-bg, #fff); font-size:.875rem; }
.table-layout-options { max-height:360px; overflow-y:auto; }
.table-layout :deep(.column-heading) { display:flex; align-items:center; gap:6px; }
.table-layout :deep(.column-heading-label) { flex:1; min-width:0; }
.table-layout :deep(th[draggable="true"]) { cursor:grab; }
.table-layout :deep(th[draggable="true"]:active) { cursor:grabbing; }
@media (min-width:768px) {
  .table-layout :deep([data-column="actions"]) { position:sticky; right:0; z-index:1; background-color:var(--bs-body-bg, #fff); box-shadow:-2px 0 4px rgba(30, 50, 80, .06); }
  .table-layout :deep(th[data-column="actions"]) { z-index:2; background-color:#f4f7fb; }
 .table-layout :deep(.d-none.d-lg-table-cell) { display:table-cell !important; } }
</style>
