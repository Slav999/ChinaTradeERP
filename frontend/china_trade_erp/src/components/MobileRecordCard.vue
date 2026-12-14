<template>
  <article class="mobile-record-card" :class="{'record-muted':muted}">
    <div v-if="$slots.selection" class="record-selection"><slot name="selection" /></div>
    <button type="button" class="record-main" :disabled="!openable" @click="$emit('open')">
      <span class="record-heading">
        <span class="record-heading-copy"><strong class="record-title" data-i18n-skip>{{ title }}</strong><small v-if="date" class="record-date">{{ date }}</small></span>
        <span class="record-status"><slot name="status"><span v-if="status" class="badge rounded-pill" :style="{backgroundColor:status.color || '#6c757d',color:'#fff'}">{{ status.display_name || status.name }}</span></slot></span>
      </span>
      <span class="record-summary"><span class="record-subtitle" data-i18n-skip>{{ subtitle || '—' }}</span><strong v-if="amount || $slots.amount" class="record-amount"><slot name="amount">{{ amount }}</slot></strong></span>
      <slot />
    </button>
    <div v-if="$slots.actions" class="record-footer">
      <div v-if="$slots.actions" class="record-actions"><slot name="actions" /></div>
    </div>
  </article>
</template>

<script setup>
defineProps({title:{type:String,required:true},subtitle:{type:String,default:''},date:{type:String,default:''},amount:{type:String,default:''},status:{type:Object,default:null},muted:{type:Boolean,default:false},openable:{type:Boolean,default:true}});
defineEmits(['open']);
</script>

<style scoped>
.mobile-record-card { border:1px solid var(--bs-border-color,#dce5ef); border-radius:14px; background:var(--bs-body-bg,#fff); overflow:hidden; }
.record-main { display:block; width:100%; padding:14px; border:0; background:transparent; color:inherit; text-align:left; }
.record-main:focus-visible { outline:2px solid var(--bs-primary); outline-offset:-3px; }
.record-heading,.record-summary { display:flex; align-items:flex-start; justify-content:space-between; gap:12px; }
.record-heading-copy { flex:1; min-width:0; }
.record-title { display:block; font-size:.95rem; overflow-wrap:anywhere; }
.record-date { display:block; margin-top:3px; color:var(--bs-secondary-color,#6c757d); font-size:.75rem; }
.record-status { max-width:55%; text-align:right; }
.record-status :deep(.badge) { white-space:normal; line-height:1.3; font-size:.7rem; }
.record-summary { margin-top:12px; align-items:center; font-size:.85rem; }
.record-subtitle { min-width:0; overflow-wrap:anywhere; color:var(--bs-secondary-color,#6c757d); }
.record-amount { flex-shrink:0; max-width:55%; text-align:right; overflow-wrap:anywhere; }
.record-footer { border-top:1px solid var(--bs-border-color,#e5eaf0); margin:0 14px; padding:10px 0; }
.record-actions { display:flex; align-items:center; flex-wrap:wrap; gap:6px; }
.record-actions :deep(.btn) { font-size:.75rem; padding:4px 8px; margin:0 !important; }
.record-selection { padding:10px 14px 0; font-size:.8rem; }
.record-muted { background:var(--bs-tertiary-bg,#f5f6f8); }
.record-main :deep(.record-facts) { display:flex; flex-wrap:wrap; gap:6px 14px; margin:10px 0 0; color:var(--bs-secondary-color,#6c757d); font-size:.75rem; }
</style>
