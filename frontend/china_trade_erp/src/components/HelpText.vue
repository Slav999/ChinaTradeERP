<template>
  <template v-for="(part, index) in parts" :key="index">
    <span v-if="part.kind === 'action'" class="help-action">{{ part.text }}</span>
    <strong v-else-if="part.kind === 'strong'">{{ part.text }}</strong>
    <template v-else>{{ part.text }}</template>
  </template>
</template>
<script setup>
import { computed } from 'vue'
import { helpTextParts } from '../utils/helpFormatting'
const props = defineProps({ text: { type: String, default: '' } })
const parts = computed(() => helpTextParts(props.text))
</script>
<style scoped>
.help-action { display: inline; padding: .08rem .32rem; border-radius: .25rem; background: rgba(44, 62, 80, .07); color: var(--bs-primary, #2c3e50); font-weight: 600; box-decoration-break: clone; -webkit-box-decoration-break: clone; line-height: 1.8; }
</style>
