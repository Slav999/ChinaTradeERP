<template>
  <main class="container py-4 payment-upload" data-i18n-skip>
    <div class="d-flex flex-wrap align-items-center justify-content-end gap-2 mb-3">
      <label for="payment-language" class="small text-muted">You can change the language here</label>
      <select id="payment-language" v-model="language" class="form-select form-select-sm w-auto" aria-label="Language">
        <option value="zh">中文</option><option value="en">English</option><option value="ru">Русский</option>
      </select>
    </div>
    <div class="card shadow-sm"><div class="card-body p-3 p-sm-4">
      <h1 class="h4">{{ text('title') }}</h1>
      <p v-if="loading" role="status">{{ text('loading') }}</p>
      <div v-else-if="unavailable" class="alert alert-secondary">{{ text('unavailable') }}</div>
      <template v-else-if="payment">
        <p class="mb-1">{{ text('order') }} <strong>№{{ payment.order_number }}</strong></p>
        <p class="text-muted mb-3">{{ text(payment.purpose || 'full') }} · {{ payment.currency_code || 'CNY' }} {{ payment.amount_cny }}</p>
        <img v-if="cardUrl" :src="cardUrl" class="payment-card-image border rounded" :alt="text('card')" />
        <a v-if="cardUrl" :href="cardUrl" :download="`payment_order_${payment.order_number}.png`" class="btn btn-outline-secondary btn-sm w-100 my-3">{{ text('download') }}</a>
        <div v-if="completed" class="alert alert-success" role="status">{{ text('success') }}</div>
        <form @submit.prevent="submit">
          <div v-if="errorKey" class="alert alert-danger" role="alert">{{ text(errorKey) }}</div>
          <fieldset :disabled="sending">
            <label for="payment-receipt" class="form-label">{{ text('receipt') }} <HelpHint :caption="text('receipt')" :content="'PNG, JPEG, PDF · ' + text('limit')" /><span class="required-marker" aria-hidden="true">*</span></label>
            <input id="payment-receipt" ref="receiptInput" type="file" multiple accept=".png,.jpg,.jpeg,.pdf" required class="form-control form-control-sm"
              @change="files = Array.from($event.target.files); requestId = ''; errorKey = ''" />
            <ul v-if="files.length" class="small mt-2 mb-1"><li v-for="(file, index) in files" :key="index">{{ file.name }}</li></ul>
            <button type="submit" class="btn btn-primary w-100" :disabled="!files.length">{{ text(sending ? 'sending' : 'send') }}</button>
          </fieldset>
        </form>
      </template>
    </div></div>
  </main>
</template>

<script>
import axios from 'axios';
import api from '../axios';

const publicApi = axios.create({baseURL:api.defaults.baseURL, withCredentials:false});
const messages = {
  en: {full:'Full payment', prepayment:'Prepayment', balance:'Final payment', title:'Payment confirmation', loading:'Loading…', order:'Order', card:'Payment card with amount and factory QR',
    download:'Download payment card PNG', receipt:'Upload payment screenshots or receipts', limit:'up to 5 files, 5 MB each, 15 MB total',
    send:'Send receipt', sending:'Saving receipt…', success:'Payment confirmation received. You can add another screenshot or an additional payment receipt below.',
    unavailable:'This payment link is unavailable or the payment details have changed. Please contact the manager.',
    invalid:'Use up to 5 PNG, JPEG or PDF files, 5 MB each and 15 MB total.', failed:'Unable to send the receipts. Please try again.',
    rejected:'The receipt did not pass the file or security check. Please choose another file.',
    scanning:'File scanning is temporarily unavailable. Please try again later.', throttled:'Too many requests. Please try again later.'},
  ru: {full:'Полная оплата', prepayment:'Предоплата', balance:'Остаток к оплате', title:'Подтверждение оплаты', loading:'Загрузка…', order:'Заказ', card:'Карточка оплаты с суммой и QR фабрики',
    download:'Скачать карточку оплаты PNG', receipt:'Загрузите скриншоты оплаты или чеки', limit:'до 5 файлов, по 5 МБ каждый, всего до 15 МБ',
    send:'Отправить чек', sending:'Сохранение чека…', success:'Чек получен. Ниже можно добавить ещё один скриншот или чек доплаты.',
    unavailable:'Ссылка недоступна или реквизиты оплаты изменились. Свяжитесь с менеджером.',
    invalid:'Выберите до 5 файлов PNG, JPEG или PDF: до 5 МБ каждый и до 15 МБ вместе.', failed:'Не удалось отправить чеки. Попробуйте ещё раз.',
    rejected:'Чек не прошёл проверку формата или безопасности. Выберите другой файл.',
    scanning:'Проверка файлов временно недоступна. Попробуйте позже.', throttled:'Слишком много запросов. Попробуйте позже.'},
  zh: {full:'全款', prepayment:'预付款', balance:'尾款', title:'付款凭证', loading:'加载中…', order:'订单', card:'包含金额和工厂付款二维码的付款卡片',
    download:'下载付款卡片 PNG', receipt:'上传付款截图或凭证（可多选）', limit:'最多 5 个文件，每个最大 5 MB，总计不超过 15 MB',
    send:'提交凭证', sending:'正在保存凭证…', success:'已收到付款凭证。您可以继续上传其他截图或补付款凭证。',
    unavailable:'此付款链接不可用，或付款信息已变更。请联系采购负责人。',
    invalid:'请上传最多 5 个 PNG、JPEG 或 PDF 文件，每个最大 5 MB，总计不超过 15 MB。', failed:'凭证提交失败，请重试。',
    rejected:'凭证未通过格式或安全检查，请选择其他文件。',
    scanning:'文件安全检查暂不可用，请稍后重试。', throttled:'请求过于频繁，请稍后重试。'},
};

export default {
  data() { return {language:'zh', token:'', loading:true,
    unavailable:false, payment:null, cardUrl:'', files:[], requestId:'', sending:false, completed:false, errorKey:''}; },
  async mounted() {
    this.portalMeta = [['robots','noindex, nofollow, noarchive'],['referrer','no-referrer']].map(([name,content]) => {
      const element = document.createElement('meta'); element.name = name; element.content = content;
      document.head.appendChild(element); return element;
    });
    this.token = new URLSearchParams(window.location.hash.slice(1)).get('token') || '';
    if (!/^[A-Za-z0-9_-]{43}$/.test(this.token)) { this.unavailable = true; this.loading = false; return; }
    try {
      const {data} = await publicApi.get('/api/public/payment-upload/', {headers:this.headers()});
      this.payment = data; this.completed = data.completed;
      const card = await publicApi.get('/api/public/payment-upload/card/', {headers:this.headers(),responseType:'blob'});
      this.cardUrl = URL.createObjectURL(card.data);
    } catch { this.unavailable = true; }
    finally { this.loading = false; }
  },
  beforeUnmount() { this.portalMeta?.forEach(element=>element.remove()); if (this.cardUrl) URL.revokeObjectURL(this.cardUrl); },
  methods: {
    text(key) { return messages[this.language][key]; },
    headers() { return {Authorization:`Payment ${this.token}`}; },
    newRequestId() {
      const bytes = crypto.getRandomValues(new Uint8Array(16));
      bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
      const hex = Array.from(bytes, byte=>byte.toString(16).padStart(2,'0')).join('');
      return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;
    },
    async submit() {
      if (this.sending) return;
      this.errorKey = '';
      if (!this.files.length || this.files.length > 5 || this.files.some(file => !/\.(png|jpe?g|pdf)$/i.test(file.name) || !file.size || file.size > 5*1024*1024)
          || this.files.reduce((total, file) => total + file.size, 0) > 15*1024*1024) { this.errorKey = 'invalid'; return; }
      if (!this.requestId) this.requestId = this.newRequestId();
      const form = new FormData(); form.append('request_id',this.requestId);
      this.files.forEach(file => form.append('receipt',file));
      this.sending = true;
      try {
        await publicApi.post('/api/public/payment-upload/',form,{headers:this.headers(),timeout:330000});
        this.completed = true; this.files = []; this.requestId = '';
        if (this.$refs.receiptInput) this.$refs.receiptInput.value = '';
      } catch (error) {
        const status = error.response?.status;
        if (status === 404) this.unavailable = true;
        this.errorKey = status === 503 ? 'scanning' : status === 429 ? 'throttled' : error.response?.data?.receipt ? 'rejected' : 'failed';
      } finally { this.sending = false; }
    },
  },
};
</script>

<style scoped>
.payment-upload { max-width: 620px; }
.payment-card-image { display: block; max-width: 100%; height: auto; margin: 0 auto; }
</style>
