<template>
  <div v-if="article" class="small text-muted mt-2" data-i18n-skip>
    {{ txt(message[0], message[1]) }}
    <button type="button" class="btn btn-link btn-sm p-0 ms-1" @click="openHelp(topic)">{{ txt('Как это сделать', 'How to do this') }}</button>
  </div>
</template>
<script setup>
import { computed } from 'vue'
import { allowedArticles, helpText as txt, openHelp } from '../help'
const props = defineProps({ topic: { type: String, required: true } })
const article = computed(() => allowedArticles().find(a => a.id === props.topic))
const message = computed(() => ({
  supplier: ['Добавьте поставщика и товары, затем создайте заказ.', 'Add a supplier and products, then create an order.'],
  samples: ['Создайте заказ образцов. При желании укажите поездку.', 'Create a sample order. Add a trip name if needed.'],
  customer: ['Добавьте покупателя и товары, затем создайте заказ.', 'Add a customer and products, then create an order.'],
  products: ['Сначала добавьте поставщика, затем заполните карточку товара.', 'Add a supplier first, then complete the product card.'],
  warehouse: ['В карточке товара включите «Складской товар». Остаток появится после приёмки или ввода вручную.', 'Enable Warehouse item in the product card. Record a receipt or enter stock manually.'],
  counterparties: ['Добавьте покупателя или поставщика. Можно выбрать обе роли.', 'Add a customer or supplier. You can select both roles.'],
})[props.topic] || ['', ''])
</script>
