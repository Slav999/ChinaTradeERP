<template>
  <button type="button" class="btn btn-outline-secondary import-button" :class="{ 'btn-sm': size === 'sm' }" @click="open"><i class="bi bi-upload me-1" aria-hidden="true"></i>{{ buttonLabel }}</button>
  <Teleport to="body">
    <div v-if="visible" class="import-preview modal" data-i18n-skip @pointerdown.stop @click.self="close">
      <section ref="dialog" class="modal-content import-dialog shadow" role="dialog" aria-modal="true" :aria-labelledby="titleId" tabindex="-1" @keydown="onKey">
        <header class="modal-header"><h2 :id="titleId" class="h5 mb-0">{{ txt('Импорт', 'Import') }}</h2><button type="button" class="btn-close" :aria-label="txt('Закрыть', 'Close')" @click="close" /></header>
        <div class="modal-body small">
          <button type="button" class="btn btn-link p-0 mb-2" @click="download">{{txt('Скачать шаблон XLSX','Download XLSX template')}}</button>
          <p>{{txt('До 500 строк и 2 МБ. Только новые записи. Все четыре поля обязательны.', 'Up to 500 rows and 2 MB. New records only. All four fields are required.')}}</p>
          <p v-if="kind==='counterparties'">{{txt('Тип — china или local. Роль — supplier, customer или both.', 'Type — china or local. Role — supplier, customer or both.')}}</p>
          <p v-else-if="kind==='products'">{{txt('Укажите код поставщика и единицу из справочника. Цену и вес заполните в карточке.', 'Use an existing supplier code and unit. Set price and weight in the product card.')}}</p>
          <p v-else>{{txt('Одинаковый номер объединяет строки заказа. Используйте уникальные номера. Заказы получат номера ERP без отправки писем.', 'Use a unique reference for each order. Repeat it to group items. ERP assigns order numbers and sends no emails.')}}</p>
          <p v-if="checked" class="text-success">{{txt('Будет создано','Records to create')}} — {{checked.count}}</p>
          <p v-if="done" class="text-success">{{txt('Создано','Created')}} — {{done}}</p>
          <p>{{ txt('Выберите файл Excel: ', 'Choose an Excel file: ') }}{{ label }}.</p>
          <label :for="fileId" class="form-label">{{ txt('Файл Excel (.xlsx)', 'Excel file (.xlsx)') }}</label>
          <input :id="fileId" type="file" accept=".xlsx" :disabled="busy" class="form-control form-control-sm" @change="choose" />
          <p v-if="error" class="text-danger mt-2 mb-0" role="alert">{{ error }}</p>
          <p v-if="fileName" class="text-muted mt-2 mb-0" role="status">{{ txt('Выбран файл: ', 'Selected file: ') }}{{ fileName }}</p>
        </div>
        <footer class="modal-footer"><button type="button" class="btn btn-outline-secondary btn-sm" @click="close">{{ txt('Закрыть', 'Close') }}</button><button type="button" class="btn btn-outline-primary btn-sm" :disabled="busy || !file || !!done" @click="submit(false)">{{ txt('Проверить','Validate') }}</button><button type="button" class="btn btn-primary btn-sm" :disabled="busy || !checked" @click="submit(true)">{{ txt('Импортировать', 'Import') }}</button></footer>
      </section>
    </div>
  </Teleport>
</template>
<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import axios from '../axios'
import {clearCacheByPrefix} from '../utils/pageCache'
import { accessState } from '../access'
import { helpText as txt } from '../help'
const props = defineProps({ kind: { type: String, required: true }, size: { type: String, default: '' } })
const names = { supplier: ['заказы поставщикам', 'supplier orders'], customer: ['заказы покупателей', 'customer orders'], products: ['товары', 'products'], counterparties: ['контрагенты', 'counterparties'] }
const label = computed(() => txt(...(names[props.kind] || ['', ''])))
const buttonLabel = computed(() => ['supplier', 'customer'].includes(props.kind) ? txt('Импорт заказов', 'Import orders') : props.kind === 'products' ? txt('Импорт товаров', 'Import products') : props.kind === 'counterparties' ? txt('Импорт контрагентов', 'Import counterparties') : txt('Импорт', 'Import'))
const emit=defineEmits(['imported'])
const checked=ref(null),busy=ref(false),file=ref(null),done=ref(0)
const endpoint = '/api/imports/'+props.kind+'/'
async function download(){
  try{
    const {data}=await axios.get(endpoint,{params:{lang:txt('ru','en')},responseType:'blob'})
    const a=document.createElement('a')
    a.download=props.kind+'.xlsx';a.href=URL.createObjectURL(data);a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }catch{error.value=txt('Не удалось скачать шаблон','Template unavailable')}
}
async function submit(commit){
  if(busy.value || !file.value || (commit && !checked.value))return
  const version=generation, data=new FormData()
  data.append('file',file.value)
  if(commit)data.append('confirmation',checked.value.confirmation)
  busy.value=true;error.value=''
  try{
    const response=await axios.post(endpoint,data,{headers:{'Content-Type':'multipart/form-data'}})
    if(version!==generation)return
    if(commit){
      checked.value=null;done.value=response.data.count
      for(const prefix of ['products:','counterparties:','counterparty-options','customer-orders:','supplier-orders:','warehouse:'])clearCacheByPrefix(prefix)
      emit('imported')
    }else checked.value=response.data
  }catch(e){
    if(version!==generation)return
    checked.value=null
    const result=e.response?.data
    error.value=result && typeof result==='object'?JSON.stringify(result).slice(0,450):txt('Не удалось обработать файл','Could not process file')
  }finally{if(version===generation)busy.value=false}
}
const visible = ref(false), fileName = ref(''), error = ref(''), dialog = ref(null)
const titleId = `import-title-${props.kind}`, fileId = `import-file-${props.kind}`
let previousFocus, previousOverflow, generation = 0
async function open() {
  const version = ++generation
  previousFocus = document.activeElement; previousOverflow = document.body.style.overflow
  fileName.value = ''; error.value = ''; visible.value = true; document.body.style.overflow = 'hidden'
  await nextTick()
  if (version === generation && visible.value) dialog.value?.focus()
}
function close() {
  generation++; checked.value=null; file.value=null; done.value=0; busy.value=false
  if (!visible.value) return
  visible.value = false; fileName.value = ''; error.value = ''
  document.body.style.overflow = previousOverflow || ''
  if (previousFocus?.isConnected) previousFocus.focus()
}
function choose(event) {
  checked.value=null; done.value=0
  file.value = event.target.files?.[0]
  error.value = ''; fileName.value = ''
  if (!file.value) return
  if (!/\.xlsx$/i.test(file.value.name)) { file.value=null; error.value = txt('Выберите файл Excel: .xlsx.', 'Choose an Excel file: .xlsx.'); event.target.value = ''; return }
  fileName.value = file.value.name
}
function onKey(event) {
  if (event.key === 'Escape') { event.stopPropagation(); close() }
  if (event.key !== 'Tab') return
  const controls = [...dialog.value.querySelectorAll('button:not(:disabled), input')]
  if (event.shiftKey && (document.activeElement === controls[0] || document.activeElement === dialog.value)) { event.preventDefault(); controls.at(-1)?.focus() }
  else if (!event.shiftKey && document.activeElement === controls.at(-1)) { event.preventDefault(); controls[0]?.focus() }
}
watch(() => [accessState.user?.id, accessState.user?.company_id], close)
onBeforeUnmount(close)
</script>
<style scoped>
.import-button { display: inline-flex; align-items: center; justify-content: center; white-space: nowrap; flex: 0 0 auto; align-self: center; }
.import-preview { position: fixed; inset: 0; z-index: 2100; display: flex; align-items: center; justify-content: center; padding: 1rem; background: #0006; }
.import-dialog { width: min(580px, 100%); max-height: 90dvh; overflow: auto; }
</style>
