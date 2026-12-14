import {computed, reactive, watch} from 'vue';
import {accessState} from '../access';

const records = reactive({});
function scopeKey(section) {
  const user = accessState.user;
  return user?.id && user?.company_id ? `last-opened:${user.company_id}:${user.id}:${section}` : null;
}
function load(key) {
  if (!key || Object.hasOwn(records, key)) return;
  try {records[key] = sessionStorage.getItem(key);} catch {records[key] = null;}
}

export function rememberOpenedRecord(section, id) {
  const key = scopeKey(section);
  if (!key || id == null || id === '' || id === 'new') return;
  records[key] = String(id);
  try {sessionStorage.setItem(key, String(id));} catch { /* Highlighting also works without browser storage. */ }
}

export function useLastOpenedRecord(section) {
  const sectionValue = () => typeof section === 'function' ? section() : section;
  const key = computed(() => scopeKey(sectionValue()));
  watch(key, load, {immediate:true});
  return {
    isLastOpened: id => Boolean(key.value && records[key.value] === String(id)),
    markOpened: id => rememberOpenedRecord(sectionValue(), id),
  };
}
