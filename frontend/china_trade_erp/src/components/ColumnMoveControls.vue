<template>
  <span v-if="index >= 0" class="column-move-controls" draggable="false" @click.stop @dragstart.prevent.stop>
    <button type="button" :disabled="disabled || index === 0" :title="$t('Move column left')" :aria-label="`${$t('Move column left')}: ${$t(label)}`" @click.stop="$emit('move', -1)"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m14 6-6 6 6 6" /></svg></button>
    <button type="button" :disabled="disabled || index === movable.length - 1" :title="$t('Move column right')" :aria-label="`${$t('Move column right')}: ${$t(label)}`" @click.stop="$emit('move', 1)"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m10 6 6 6-6 6" /></svg></button>
  </span>
</template>

<script setup>
import { computed } from 'vue';
const props = defineProps({ columns:{type:Array,required:true}, columnKey:{type:String,required:true}, disabled:{type:Boolean,default:false} });
defineEmits(['move']);
const movable = computed(() => props.columns.filter(column => column.key !== 'actions'));
const index = computed(() => movable.value.findIndex(column => column.key === props.columnKey));
const label = computed(() => movable.value[index.value]?.label || '');
</script>

<style scoped>
.column-move-controls { display:inline-flex; flex-shrink:0; gap:1px; vertical-align:middle; }
.column-move-controls button { display:grid; place-items:center; width:20px; height:22px; padding:0; border:0; border-radius:4px; background:transparent; color:#526987; }
.column-move-controls button:hover:not(:disabled) { color:var(--bs-primary); background:#e4edf9; }
.column-move-controls button:focus-visible { outline:2px solid var(--bs-primary); outline-offset:1px; }
.column-move-controls button:disabled { opacity:.25; }
</style>
