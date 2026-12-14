<template>
  <button type="button" class="btn btn-outline-secondary d-inline-flex align-items-center" :disabled="busy" @click="download" data-i18n-skip><i class="bi bi-download me-1" aria-hidden="true"></i>{{ busy ? txt('Подождите…', 'Wait...') : kind === 'products' ? txt('Экспорт товаров', 'Export products') : txt('Экспорт контрагентов', 'Export counterparties') }}</button>
</template>
<script setup>
import { showNotice } from '../utils/confirmDelete';
import { ref } from 'vue'
import axios from '../axios'
import { helpText as txt } from '../help'
const props = defineProps({ kind: { type: String, required: true }, params: { type: Object, default: () => ({}) } })
const busy = ref(false)
async function download() {
  if (busy.value) return
  busy.value = true
  try {
    const { page, page_size, ...filters } = props.params
    const { data } = await axios.get(`/api/${props.kind}/export/`, { params: filters, responseType: 'blob' })
    const url = URL.createObjectURL(data), link = document.createElement('a')
    link.href = url; link.download = props.kind === 'products' ? txt('Товары.xlsx', 'Products.xlsx') : txt('Контрагенты.xlsx', 'Counterparties.xlsx'); link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch { showNotice(txt('Не удалось выгрузить список. Попробуйте ещё раз.', 'Unable to export the list. Please try again.')) }
  finally { busy.value = false }
}
</script>
