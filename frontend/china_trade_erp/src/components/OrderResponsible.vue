<template>
  <label class="order-responsible" @focusout="leave">
    <span class="text-muted">{{ $t('Responsible') }} <HelpHint hint="responsible" /></span>
    <input class="form-control form-control-sm" :value="query" :disabled="disabled" :aria-label="$t('Responsible')" :placeholder="$t('Search by name')" :aria-expanded="open" autocomplete="off" @focus="focus" @input="input" @keydown.esc="close" @keydown.enter.prevent="options.length === 1 && choose(options[0])">
    <span v-if="open && !disabled" class="responsible-options shadow-sm">
      <button v-for="option in options.slice(0,5)" :key="option.id" type="button" data-i18n-skip @mousedown.prevent @click.prevent="choose(option)">{{ option.name }}</button>
      <small v-if="!options.length" class="text-muted px-2 py-1 d-block">{{ $t(failed ? 'Unable to load employees.' : 'No matches') }}</small>
    </span>
  </label>
</template>

<script setup>
import { onBeforeUnmount, ref, watch } from 'vue';
import axios from '../axios';
import { accessState } from '../access';
const props = defineProps({modelValue:{default:''},person:{type:Object,default:null},kind:{type:String,required:true},disabled:{type:Boolean,default:false},newOrder:{type:Boolean,default:false}});
const emit = defineEmits(['update:modelValue','selected']);
const query = ref(''), open = ref(false), options = ref([]), failed = ref(false);
let timer, sequence = 0;
function label() { const user=accessState.user; return props.person?.name || (props.newOrder && user ? [user.last_name,user.first_name].filter(Boolean).join(' ') || user.username : ''); }
watch(() => [props.person,props.modelValue,props.newOrder], () => { query.value=label(); },{immediate:true});
async function search(value) {
  const current=++sequence, company=accessState.user?.company_id;
  failed.value=false;
  try { const {data}=await axios.get('/api/order-responsibles/',{params:{kind:props.kind,q:value}}); if (current===sequence && company===accessState.user?.company_id) options.value=data; }
  catch { if(current===sequence){options.value=[];failed.value=true;} }
}
function focus() { open.value=true; search(''); }
function input(event) { sequence++; options.value=[]; query.value=event.target.value; open.value=true; clearTimeout(timer); timer=setTimeout(()=>search(query.value),250); }
function choose(person) { emit('update:modelValue',person.id); emit('selected',person); query.value=person.name; close(); }
function close() { open.value=false; clearTimeout(timer); sequence++; }
function leave(event) { if(!event.currentTarget.contains(event.relatedTarget)){close();query.value=label();} }
onBeforeUnmount(()=>{clearTimeout(timer);sequence++;});
</script>

<style scoped>
.order-responsible { position:relative; display:block; width:210px; height:31px; max-width:100%; margin:0; font-size:.7rem; font-weight:400; }
.order-responsible > .text-muted { position:absolute; left:0; top:-15px; line-height:1; }
.order-responsible :deep(.help-hint-button) { line-height: 1; font-size: .75rem; }
.order-responsible input { height:31px; font-size:.875rem; }
.responsible-options { position:absolute; top:100%; left:0; right:0; z-index:1050; padding:4px; border:1px solid #dbe5ef; border-radius:8px; background:var(--bs-body-bg,#fff); }
.responsible-options button { display:block; width:100%; border:0; background:transparent; text-align:left; font-size:.8rem; padding:7px; border-radius:5px; }
.responsible-options button:hover,.responsible-options button:focus-visible { background:#edf4ff; }
</style>
