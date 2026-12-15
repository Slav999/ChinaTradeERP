<template>
  <aside v-if="rows.length" data-i18n-skip class="access card shadow p-3 small" role="status">
    <div v-for="row in rows" :key="row.id" class="mb-2">
      <strong>{{ row.name }} · {{ row.approved ? txt('Просмотр до ', 'Read access until ')+new Date(row.expires).toLocaleTimeString() : txt('Запрос доступа','Access request') }}</strong>
      <p class="my-1">{{ row.reason }}</p>
      <p>{{ txt('Только просмотр товаров, остатков и статусов заказов. Без цен, файлов и чатов.', 'Read-only access to products, stock and order statuses. No prices, files or chats.') }}</p>
      <button v-if="!row.approved" :disabled="busy" @click="respond(row,'allow')" class="btn btn-sm btn-primary me-2">{{ txt('Разрешить на 30 минут','Allow for 30 minutes') }}</button>
      <button :disabled="busy" @click="respond(row,'end')" class="btn btn-sm btn-outline-secondary">{{ row.approved ? txt('Отозвать','Revoke') : txt('Отклонить','Decline') }}</button>
    </div>
    <span v-if="failed">{{ txt('Не удалось обновить. Повторите попытку.', 'Update failed. Please retry.') }}</span>
  </aside>
</template>
<script setup>
import {ref,computed,watch,onBeforeUnmount} from 'vue'
import axios from '../axios'
import {accessState} from '../access'
import {helpText as txt} from '../help'
const rows=ref([]),busy=ref(false),failed=ref(false)
const identity=computed(()=>accessState.user?.is_company_owner ? [accessState.user.id, accessState.user.company_id].join('/') : '')
const url='/api/help/assistance/'
let generation=0, connected=false
async function load(){
  const version=++generation
  if(!identity.value) return
  try {
    const {data}=await axios.get(url)
    if(version===generation){rows.value=data;failed.value=false}
  } catch {if(version===generation) failed.value=true}
}
async function respond(row,action){
  busy.value=true
  try {await axios.post(url,{id:row.id,action});await load()} catch {failed.value=true}
  finally {busy.value=false}
}
watch(identity,()=>{rows.value=[];load()},{immediate:true})
function refresh(e){if(e.detail?.topics?.includes('support'))load()}
function status(e){connected=!!e.detail?.connected;if(connected)load()}
window.addEventListener('realtime-refresh',refresh)
window.addEventListener('realtime-status',status)
const timer=setInterval(()=>{if(!connected||rows.value.length)load()},30000)
onBeforeUnmount(()=>{generation++;clearInterval(timer);window.removeEventListener('realtime-refresh',refresh);window.removeEventListener('realtime-status',status)})
</script>
<style scoped>.access{position:fixed;right:1rem;top:4rem;width:min(390px,92vw);max-height:70vh;overflow:auto;overflow-wrap:anywhere;z-index:1080}</style>
