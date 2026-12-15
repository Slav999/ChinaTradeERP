<template>
  <details class="border-top mt-3 pt-3" data-i18n-skip @toggle="onToggle">
    <summary>{{ txt('Взаимозачёт депозитов', 'Deposit offset') }} <HelpHint :caption="txt('Взаимозачёт депозитов', 'Deposit offset')" :content="txt('Уменьшает депозит покупателя и депозит поставщика на одну сумму в одной валюте. Деньги в банке не переводятся. Для разных валют взаимозачёт недоступен.', 'Reduces both customer and supplier deposits by the same amount in the same currency. No bank transfer is made. Different currencies cannot be offset.')" /></summary>
    <div v-if="error" class="alert alert-warning small py-2" role="alert">{{ error }}</div>
    <div class="row g-2 mb-2">
      <div class="col-sm-3"><label class="form-label small">{{ txt('Валюта', 'Currency') }}</label><select v-model="currency" class="form-select form-select-sm" :disabled="busy || !!reversing"><option value="">—</option><option v-for="row in eligible" :key="row.currency_code" :value="row.currency_code">{{ row.currency_code }}</option></select></div>
      <div class="col-sm-3"><label class="form-label small">{{ txt('Сумма', 'Amount') }}</label><input v-model="amount" type="number" min="0.01" step="0.01" :max="maximum" class="form-control form-control-sm" :disabled="busy || !!reversing" /></div>
      <div class="col-sm-6"><label class="form-label small">{{ txt('Основание', 'Reason') }}</label><input v-model.trim="comment" maxlength="500" class="form-control form-control-sm" :disabled="busy" /></div>
    </div>
    <button v-if="!busy && (amount || comment || reversing)" type="button" class="btn btn-link btn-sm p-0 mb-2" @click="amount='';comment='';reversing=null;error=''">{{ txt('Очистить', 'Clear') }}</button>
    <p v-if="selected" class="small">{{ txt('Поставщик', 'Supplier') }}: {{ selected.supplier }} · {{ txt('Покупатель', 'Customer') }}: {{ selected.customer }} {{ currency }}. {{ txt('Можно зачесть до', 'Maximum offset') }} {{ maximum }}.</p>
    <button v-if="!reversing" type="button" class="btn btn-sm btn-outline-primary" :disabled="busy || !currency || !(Number(amount) > 0) || Number(amount) > maximum || !comment" @click="submit">{{ txt('Провести взаимозачёт', 'Record offset') }}</button>
    <template v-else><button type="button" class="btn btn-sm btn-outline-danger" :disabled="busy || !comment" @click="reverse">{{ txt('Отменить взаимозачёт', 'Reverse offset') }} #{{ reversing.id }}</button><button type="button" class="btn btn-sm btn-link" :disabled="busy" @click="reversing = null; comment = ''">{{ txt('Назад', 'Back') }}</button></template>
    <div v-for="entry in entries" :key="entry.id" class="small border-top py-2 mt-2">
      <strong>#{{ entry.id }} · {{ entry.amount }} {{ entry.currency_code }}</strong> · {{ new Date(entry.created_at).toLocaleString() }} · {{ $auditActor(entry.created_by) }}<br />{{ entry.comment }}
      <div v-if="entry.reversed_at" class="text-muted">{{ txt('Отменён', 'Reversed') }} · {{ new Date(entry.reversed_at).toLocaleString() }} · {{ $auditActor(entry.reversed_by) }} · {{ entry.reversal_comment }}</div>
      <button v-else type="button" class="btn btn-link btn-sm p-0 ms-2" :disabled="busy" @click="reversing = entry; comment = ''">{{ txt('Отменить', 'Reverse') }}</button>
    </div>
  </details>
</template>
<script setup>
import { askAction } from '../utils/confirmDelete';
import { computed, ref, watch } from 'vue'
import axios from '../axios'
import { helpText as txt } from '../help'
const props = defineProps({ counterpartyId: {type:Number,required:true} })
const emit = defineEmits(['changed'])
const balances=ref([]), entries=ref([]), currency=ref(''), amount=ref(''), comment=ref(''), busy=ref(false), error=ref(''), reversing=ref(null)
const eligible=computed(()=>balances.value.filter(row=>Number(row.supplier)>0 && Number(row.customer)>0))
const selected=computed(()=>balances.value.find(row=>row.currency_code===currency.value))
const maximum=computed(()=>selected.value ? Math.min(Number(selected.value.supplier),Number(selected.value.customer)) : 0)
let pending=null, generation=0
watch(()=>props.counterpartyId,()=>{generation++; balances.value=[];entries.value=[];currency.value='';amount.value='';comment.value='';error.value='';reversing.value=null;pending=null})
function apply(data) {balances.value=data.balances;entries.value=data.entries}
function fail(e) {
  const translations = {
    'Amount exceeds one of the deposit balances in this currency.': 'Сумма превышает один из депозитов в выбранной валюте.',
    'Both supplier and customer roles are required.': 'У контрагента должны быть роли покупателя и поставщика.',
    'Request already used with different data.': 'Этот запрос уже проведён с другими данными. Обновите историю.',
    'This offset was already reversed with a different reason.': 'Этот взаимозачёт уже отменён с другим основанием.'
  }
  error.value=Object.values(e.response?.data || {}).flat().map(value=>txt(translations[value] || value,value)).join(' ') || txt('Не удалось выполнить операцию.', 'Unable to complete the operation.')
}
async function load() { const version=generation;try {const {data}=await axios.get(`/api/counterparties/${props.counterpartyId}/deposit-offsets/`);if(version===generation)apply(data)}catch(e){if(version===generation)fail(e)} }
function onToggle(event) {if(event.target.open)load()}
async function submit() {
  if(busy.value)return
  if(!await askAction(txt(`Уменьшить оба депозита на ${amount.value} ${currency.value}?`, `Reduce both deposits by ${amount.value} ${currency.value}?`)))return
  const version=generation, signature=JSON.stringify([props.counterpartyId,currency.value,amount.value,comment.value])
  if(pending?.signature!==signature)pending={signature,id:crypto.randomUUID()}
  busy.value=true;error.value=''
  try {const {data}=await axios.post(`/api/counterparties/${props.counterpartyId}/deposit-offsets/`,{amount:amount.value,currency_code:currency.value,comment:comment.value,request_id:pending.id});if(version===generation){apply(data);amount.value='';comment.value='';pending=null;emit('changed')}}catch(e){if(version===generation)fail(e)}finally{busy.value=false}
}
async function reverse() {
  if(busy.value || !reversing.value)return
  if(!await askAction(txt(`Вернуть ${reversing.value.amount} ${reversing.value.currency_code} на оба депозита?`, `Restore ${reversing.value.amount} ${reversing.value.currency_code} to both deposits?`)))return
  const version=generation;busy.value=true;error.value=''
  try {await axios.post(`/api/counterparties/${props.counterpartyId}/deposit-offsets/${reversing.value.id}/reverse/`,{comment:comment.value});if(version===generation){reversing.value=null;comment.value='';await load();emit('changed')}}catch(e){if(version===generation)fail(e)}finally{busy.value=false}
}
function canClose() {
  if (busy.value || amount.value || comment.value || reversing.value) { error.value=txt('Завершите взаимозачёт или очистите введённые данные.', 'Complete the offset or clear its draft.'); return false }
  return true
}
defineExpose({canClose})
</script>

