import { shallowRef } from 'vue';

export const deletionRequest = shallowRef(null);
let resolveRequest = null;

// A second click must not open another dialog or repeat the same deletion.
export function requestDialog(message, kind) {
  if (resolveRequest) return Promise.resolve(false);
  return new Promise(resolve => {
    resolveRequest = resolve;
    deletionRequest.value = { message, kind };
  });
}

export function settleDeletion(confirmed = false) {
  const resolve = resolveRequest;
  const kind = deletionRequest.value?.kind
  resolveRequest = null;
  deletionRequest.value = null;
  if (kind === 'exit') resolve?.(['save','discard'].includes(confirmed) ? confirmed : false)
  else if (kind === 'reason') resolve?.(typeof confirmed === 'string' ? confirmed : null)
  else resolve?.(confirmed === true)
}

export const confirmDelete = message => requestDialog(message, 'delete')
export const askAction = message => requestDialog(message, 'action')
export const chooseExit = () => requestDialog('Save changes before leaving?', 'exit')
export async function askReason(message) {
  const result = await requestDialog(message, 'reason')
  return typeof result === 'string' ? result : null
}
export const notice = shallowRef('')
let timeout
export function showNotice(message) {
  clearTimeout(timeout)
  notice.value = String(message || '')
  timeout = setTimeout(() => { notice.value = '' }, 8000)
}
