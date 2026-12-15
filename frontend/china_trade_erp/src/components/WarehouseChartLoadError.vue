<template>
  <div class="alert alert-warning d-flex flex-wrap align-items-center gap-2" role="alert" data-i18n-skip>
    <span>{{ txt('Не удалось загрузить график.', 'Unable to load the chart.') }}</span>
    <button type="button" class="btn btn-sm btn-outline-secondary" @click="reload">{{ txt('Обновить страницу', 'Reload page') }}</button>
  </div>
</template>
<script setup>
import { helpText as txt } from '../help'
function reload() { window.location.reload() }
</script>
