<template>
  <div v-if="notice" role="alert" class="alert alert-warning shadow notice d-flex gap-3">{{ $t(notice) }}
    <button type="button" class="btn-close flex-shrink-0" :aria-label="$t('Close')" @click="notice = ''"></button>
  </div>
  <dialog ref="dialog" class="delete-confirmation" aria-labelledby="delete-confirmation-title" aria-describedby="delete-confirmation-message" @cancel.prevent="settleDeletion(false)" @keydown="keepFocus">
    <div v-if="deletionRequest" class="modal-content border-0">
      <div class="modal-header border-0 pb-0">
        <h5 id="delete-confirmation-title" class="modal-title">{{ kind === 'delete' ? $t('Confirm deletion') : label('Подтверждение','Confirmation') }}</h5>
        <button type="button" class="btn-close" :aria-label="$t('Cancel')" @click="settleDeletion(false)"></button>
      </div>
      <div class="modal-body d-flex gap-3 align-items-start">
        <span v-if="kind === 'delete'" class="deletion-icon"  aria-hidden="true"><i class="bi bi-trash3"></i></span>
        <p id="delete-confirmation-message" class="mb-0 deletion-message" data-i18n-skip>{{ $t(deletionRequest.message) }}</p>
      </div>
      <div v-if="kind === 'reason'" class="px-4 pb-3"><textarea v-model="reason" class="form-control" rows="3" aria-labelledby="delete-confirmation-message"></textarea></div>
      <div class="modal-footer border-0 pt-0 gap-2">
        <button ref="cancelButton" type="button" class="btn btn-outline-secondary" autofocus @click="settleDeletion(false)">{{ $t('Cancel') }}</button>
        <template v-if="kind === 'exit'">
          <button type="button" class="btn btn-outline-danger" @click="settleDeletion('discard')">{{ label('Выйти без сохранения','Leave without saving') }}</button>
          <button type="button" class="btn btn-primary" @click="settleDeletion('save')">{{ $t('Save') }}</button>
        </template>
        <button v-else-if="kind !== 'delete'" type="button" class="btn btn-primary" @click="settleDeletion(kind === 'reason' ? reason : true)">{{ label('Подтвердить','Confirm') }}</button>
        <button v-else type="button" class="btn btn-danger"  @click="settleDeletion(true)">{{ $t('Delete') }}</button>
      </div>
    </div>
  </dialog>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { notice, deletionRequest, settleDeletion } from '../utils/confirmDelete';
import { accessState } from '../access';

const dialog = ref(null), cancelButton = ref(null);
import { languageState } from '../i18n'
const label = (ru,en) => languageState.locale === 'en' ? en : ru
const kind = computed(() => deletionRequest.value?.kind)
const reason = ref('')
const route = useRoute();
let returnFocus = null;
watch(deletionRequest, async request => {
  if (request) {
    reason.value = '';
    returnFocus = document.activeElement;
    await nextTick();
    if (!deletionRequest.value || !dialog.value) return;
    dialog.value.showModal();
    cancelButton.value?.focus();
  } else {
    dialog.value?.close();
    if (returnFocus?.isConnected) returnFocus.focus();
    returnFocus = null;
  }
});
watch(() => route.fullPath, () => settleDeletion(false));
watch(() => [accessState.user?.id, accessState.user?.company_id], () => { notice.value = ''; settleDeletion(false) });
onBeforeUnmount(() => settleDeletion(false));
function keepFocus(event) {
  if (event.key !== 'Tab') return;
  const buttons = [...dialog.value.querySelectorAll('button:not(:disabled)')];
  const first = buttons[0], last = buttons[buttons.length - 1];
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
}
</script>

<style scoped>
.notice {position:fixed; top:1rem; left:50%; transform:translateX(-50%); z-index:99999; max-height:50vh; overflow:auto; overflow-wrap:anywhere; width:min(480px,94vw); justify-content:space-between; white-space:pre-wrap}
.delete-confirmation .modal-footer { display:flex; flex-wrap:wrap; justify-content:flex-end }

.delete-confirmation { width: min(440px, calc(100vw - 32px)); padding: 0; border: 0; border-radius: 16px; color: var(--bs-body-color); background: var(--bs-body-bg); box-shadow: 0 20px 70px rgba(22, 43, 72, .25); }
.delete-confirmation::backdrop { background: rgba(22, 34, 54, .42); }
.delete-confirmation .modal-header { padding: 24px 24px 12px; }
.delete-confirmation .modal-body { padding: 12px 24px 24px; }
.delete-confirmation .modal-footer { padding: 0 24px 24px; }
.deletion-icon { display: grid; place-items: center; flex: 0 0 40px; height: 40px; border-radius: 12px; background: var(--bs-danger-bg-subtle, #fce9eb); color: var(--bs-danger); font-size: 20px; }
.deletion-message { white-space: pre-wrap; overflow-wrap: anywhere; align-self: center; }
</style>
