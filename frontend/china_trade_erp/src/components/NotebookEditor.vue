<template>
  <form class="note-inline-editor" @submit.prevent="$emit('save')">
    <textarea ref="textInput" v-model="draft.body" required maxlength="20000" :rows="draft.id ? 6 : 3" class="form-control form-control-sm" :disabled="disabled" :aria-label="$t('Note text')" :placeholder="$t('Start writing here…')"></textarea>
    <div v-if="draft.body.length || draft.id || draft.reminderEnabled" class="mt-2">
      <div class="d-flex flex-wrap align-items-center gap-2">
        <button class="btn btn-sm btn-primary" :disabled="disabled || !draft.body.trim() || (draft.reminderEnabled && !draft.reminderLocal)">{{ $t('Save') }}</button>
        <label class="form-check mb-0 small"><input v-model="draft.reminderEnabled" type="checkbox" class="form-check-input" :disabled="disabled">{{ $t('Remind me') }}</label>
        <button type="button" class="btn btn-sm btn-light ms-auto" :disabled="disabled" @click="$emit('cancel')">{{ $t('Cancel') }}</button>
      </div>
      <div v-if="draft.reminderEnabled" class="mt-2"><input v-model="draft.reminderLocal" type="datetime-local" required class="form-control form-control-sm" :disabled="disabled" :aria-label="$t('Reminder date and time')"></div>
    </div>
  </form>
</template>

<script setup>
import { onMounted, ref } from 'vue';
const props = defineProps({draft:{type:Object,required:true},disabled:Boolean});
defineEmits(['save','cancel']);
const textInput = ref(null);
onMounted(() => {
  if (props.draft.id && textInput.value) {
    textInput.value.focus({preventScroll:true});
    textInput.value.setSelectionRange(props.draft.body.length,props.draft.body.length);
  }
});
</script>
