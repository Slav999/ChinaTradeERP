<template>
  <template v-for="(block, index) in body.split('\n\n')" :key="index">
    <section v-if="article.id === 'start'" class="mb-3">
      <h4 class="h6 mb-1"><HelpText :text="block.split('\n')[0]" /></h4>
      <p class="help-answer mb-0"><HelpText :text="block.split('\n').slice(1).join('\n')" /></p>
      <a v-for="link in linksForBlock(block)" :key="link.id" :href="`#help-question-${link.id}`" class="small d-inline-block mt-1" @click.prevent="$emit('topic', link.id)">{{ helpText('Подробнее: ', 'Read more: ') }}{{ helpText(link.title, link.titleEn) }}</a>
    </section>
    <p v-else class="help-answer">
      <template v-for="(line, lineIndex) in block.split('\n')" :key="lineIndex">
        <br v-if="lineIndex" />
        <template v-if="line.includes(' — ') && line.indexOf(' — ') < 70">
          <strong><HelpText :text="line.slice(0, line.indexOf(' — '))" /></strong><HelpText :text="line.slice(line.indexOf(' — '))" />
        </template>
        <template v-else-if="line.includes(':') && line.indexOf(':') < 70 && !line.includes('://')">
          <strong><HelpText :text="line.slice(0, line.indexOf(':') + 1)" /></strong><HelpText :text="line.slice(line.indexOf(':') + 1)" />
        </template>
        <HelpText v-else :text="line" />
      </template>
    </p>
  </template>
  <nav v-if="article.id !== 'start' && related.length" class="help-related mt-3 pt-2 border-top" :aria-label="helpText('Связанные вопросы', 'Related questions')">
    <span class="small text-muted">{{ helpText('Смотрите также:', 'See also:') }}</span>
    <a v-for="link in related" :key="link.id" :href="`#help-question-${link.id}`" class="small d-block mt-1" @click.prevent="$emit('topic', link.id)">{{ helpText(link.title, link.titleEn) }}</a>
  </nav>
</template>
<script setup>
import { computed } from 'vue'
import { allowedArticles, helpRelated, setupSectionTopics, helpText } from '../help'
import HelpText from './HelpText.vue'
const props = defineProps({ articles: Array, article: { type: Object, required: true } })
defineEmits(['topic'])
const body = computed(() => helpText(props.article.body, props.article.bodyEn))
const available = computed(() => props.articles || allowedArticles())
const findTopics = topics => (topics || []).map(id => available.value.find(a => a.id === id)).filter(Boolean)
const related = computed(() => findTopics(helpRelated[props.article.id]))
function linksForBlock(block) { return findTopics(setupSectionTopics[block.split('\n')[0]]) }
</script>
<style scoped>
.help-answer { font-size: .9rem; line-height: 1.8; overflow-wrap: anywhere; }
.help-answer:last-child { margin-bottom: 0; }
</style>
