<template>
  <main class="container py-4 supplier-upload" data-i18n-skip>
    <div class="d-flex justify-content-end mb-3">
      <select v-model="language" class="form-select form-select-sm w-auto" aria-label="Language">
        <option value="zh">中文</option><option value="en">English</option><option value="ru">Русский</option>
      </select>
    </div>
    <div class="card shadow-sm">
      <div class="card-body p-3 p-sm-4">
        <h1 class="h4">{{ text('title') }}</h1>
        <p v-if="loading" role="status">{{ text('loading') }}</p>
        <div v-else-if="unavailable" class="alert alert-secondary">{{ text('unavailable') }}</div>
        <template v-else-if="order">
          <p class="mb-1">{{ text('order') }} <strong>№{{ order.order_number }}</strong></p>
          <p class="text-muted">{{ order.supplier }}</p>
          <div v-if="success" class="alert alert-success" role="status">{{ text('success') }}</div>
          <div v-if="error" class="alert alert-danger" role="alert">{{ error }}</div>
          <form @submit.prevent="submit">
            <fieldset :disabled="sending">
              <div class="border rounded p-3 mb-3">
                <h2 class="h6">{{ text('proforma') }}</h2>
                <label for="proforma-file" class="form-label small">{{ text('file') }} <HelpHint :caption="text('file')" :content="'PDF, XLSX, XLS, PNG, JPEG · ' + text('limit')" /></label>
                <input id="proforma-file" ref="fileInput" type="file" accept=".pdf,.xlsx,.xls,.png,.jpg,.jpeg" class="form-control form-control-sm" @change="file = $event.target.files[0] || null; resetRequest()" />
                <label for="proforma-amount" class="form-label small">{{ text('amount') }} <HelpHint :caption="text('amount')" :content="text('amountHint')" />, {{ order.currency_code || 'CNY' }}</label>
                <input id="proforma-amount" v-model="amount" type="number" inputmode="decimal" step="0.01" min="0.01" max="9999999999.99" class="money-input form-control form-control-sm" @input="resetRequest" />
              </div>
              <div class="border rounded p-3 mb-3">
                <h2 class="h6">{{ text('shipment') }}</h2>
                <label for="supplier-track" class="form-label small">{{ text('track') }}</label>
                <input id="supplier-track" v-model.trim="track" maxlength="200" class="form-control form-control-sm mb-3" @input="isFullyShipped = null; resetRequest()" />
                <label for="supplier-date" class="form-label small">{{ text('date') }}<span v-if="track" class="text-danger"> *</span></label>
                <input id="supplier-date" v-model="date" type="date" :required="!!track" class="form-control form-control-sm" @input="resetRequest" />
                <fieldset v-if="track" class="mt-3">
                  <legend class="form-label small mb-2">{{ text('fullShipment') }} <span class="text-danger">*</span></legend>
                  <div class="form-check">
                    <input id="shipment-full" v-model="isFullyShipped" :value="true" type="radio" name="full-shipment" class="form-check-input" required @change="resetRequest" />
                    <label for="shipment-full" class="form-check-label small">{{ text('fullYes') }}<span class="required-marker" aria-hidden="true">*</span></label>
                  </div>
                  <div class="form-check">
                    <input id="shipment-partial" v-model="isFullyShipped" :value="false" type="radio" name="full-shipment" class="form-check-input" required @change="resetRequest" />
                    <label for="shipment-partial" class="form-check-label small">{{ text('fullNo') }}<span class="required-marker" aria-hidden="true">*</span></label>
                  </div>
                </fieldset>
              </div>
              <button type="submit" class="btn btn-primary w-100" :disabled="!file && !amount && !track">{{ text(sending ? 'sending' : 'send') }}</button>
            </fieldset>
          </form>
        </template>
      </div>
    </div>
  </main>
</template>

<script>
import axios from 'axios';
import api from '../axios';

// No staff cookies, refresh interceptor or navigation-to-login on the public page.
const publicApi = axios.create({ baseURL: api.defaults.baseURL, withCredentials: false });
const messages = {
  en: {
    title: 'Documents and shipment', loading: 'Loading…', unavailable: 'This link is unavailable. Please contact your manager.',
    order: 'Order',
    proforma: 'Proforma', file: 'Document or screenshot', limit: 'up to 5 MB', amount: 'Amount on proforma',
    amountHint: 'The manager will verify this amount against the document.', shipment: 'Shipment', track: 'Tracking number (within China)',
    date: 'Actual shipment date', dateRequired: 'Enter the actual factory shipment date for this tracking number.',
    fullShipment: 'Has the entire order shipped?', fullYes: 'Yes, the entire order', fullNo: 'No, only part of the order',
    fullRequired: 'Choose whether the entire order has shipped.',
    send: 'Send data', sending: 'Sending and checking…', success: 'Data received. The manager will review it. You can return here later.',
    failed: 'Unable to send data. Check the fields and try again.', scanning: 'File scanning is unavailable. Try again later, or send the tracking number separately.',
    invalidFile: 'Use PDF, XLSX, XLS, PNG or JPEG up to 5 MB.', invalidTrack: 'Use letters, digits, spaces, dots, hyphens, underscores or slashes for the tracking number.',
    dateNeedsTrack: 'Enter a tracking number with the shipment date.', rejected: 'The document did not pass validation or the security check. Please use another file.',
    throttled: 'Too many requests. Please try again later.',
  },
  ru: {
    title: 'Документы и отгрузка', loading: 'Загрузка…', unavailable: 'Ссылка недоступна. Свяжитесь с менеджером.', order: 'Заказ',
    proforma: 'Проформа', file: 'Документ или скриншот', limit: 'до 5 МБ', amount: 'Сумма по проформе',
    fullShipment: 'Заказ отправлен полностью?', fullYes: 'Да, весь заказ', fullNo: 'Нет, только часть заказа',
    fullRequired: 'Укажите, отправлен ли заказ полностью.',
    amountHint: 'Менеджер сверит сумму с документом.', shipment: 'Отгрузка', track: 'Трек-номер (по Китаю)', date: 'Фактическая дата отгрузки', dateRequired: 'Укажите фактическую дату отправки с фабрики для этого трека.', send: 'Отправить данные',
    sending: 'Отправка и проверка…', success: 'Данные получены. Менеджер их проверит. Можно вернуться по этой ссылке позже.',
    failed: 'Не удалось отправить данные. Проверьте поля и повторите попытку.', scanning: 'Проверка файлов недоступна. Попробуйте позже или отправьте трек отдельно.',
    invalidFile: 'Выберите PDF, XLSX, XLS, PNG или JPEG размером до 5 МБ.', invalidTrack: 'В треке допустимы латинские буквы, цифры, пробелы, точки, дефисы, подчёркивания и косые черты.',
    dateNeedsTrack: 'Укажите трек-номер вместе с датой отгрузки.', rejected: 'Документ не прошёл проверку формата или безопасности. Выберите другой файл.',
    throttled: 'Слишком много запросов. Попробуйте позже.',
  },
  zh: {
    title: '文件与发货信息', loading: '加载中…', unavailable: '此链接不可用，请联系采购负责人。', order: '订单',
    proforma: '形式发票', file: '文件或截图', limit: '最大 5 MB', amount: '形式发票金额',
    fullShipment: '订单是否已全部发货？', fullYes: '是，已全部发货', fullNo: '否，仅部分发货',
    fullRequired: '请选择订单是否已全部发货。',
    amountHint: '采购负责人将核对发票金额。', shipment: '发货信息', track: '运单号（中国境内）', date: '实际发货日期', dateRequired: '填写快递单号时，请提供工厂实际发货日期。', send: '提交', sending: '正在提交并检查…',
    success: '已收到资料，采购负责人将进行审核。您可以稍后再次使用此链接。', failed: '提交失败，请检查填写内容后重试。',
    scanning: '文件安全检查暂不可用，请稍后重试，或先单独提交快递单号。', invalidFile: '请上传 PDF、XLSX、XLS、PNG 或 JPEG，最大 5 MB。',
    invalidTrack: '快递单号仅支持英文字母、数字、空格、点、连字符、下划线和斜杠。', dateNeedsTrack: '填写发货日期时，请同时填写快递单号。',
    rejected: '文件未通过格式或安全检查，请选择其他文件。', throttled: '请求过于频繁，请稍后再试。',
  },
};

export default {
  data() {
    return { language: 'zh', token: '', order: null, loading: true,
      unavailable: false, file: null, amount: '', track: '', date: '', isFullyShipped: null, sending: false, success: false, error: '', requestId: '' };
  },
  async mounted() {
    this.portalMeta = [['robots', 'noindex, nofollow, noarchive'], ['referrer', 'no-referrer']].map(([name, content]) => {
      const element = document.createElement('meta');
      element.name = name; element.content = content; document.head.appendChild(element);
      return element;
    });
    this.token = new URLSearchParams(window.location.hash.slice(1)).get('token') || '';
    if (!/^[A-Za-z0-9_-]{43}$/.test(this.token)) { this.unavailable = true; this.loading = false; return; }
    try {
      const { data } = await publicApi.get('/api/public/supplier-upload/', { headers: this.headers() });
      this.order = data;
    } catch { this.unavailable = true; }
    finally { this.loading = false; }
  },
  beforeUnmount() { this.portalMeta?.forEach(element => element.remove()); },
  methods: {
    text(key) { return messages[this.language][key]; },
    headers() { return { Authorization: `Supplier ${this.token}` }; },
    resetRequest() { this.requestId = ''; this.success = false; },
    newRequestId() {
      const bytes = crypto.getRandomValues(new Uint8Array(16));
      bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
      const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
      return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
    },
    async submit() {
      if (this.sending) return;
      this.error = ''; this.success = false;
      if (this.file && (!/\.(pdf|xlsx|xls|png|jpe?g)$/i.test(this.file.name) || this.file.size > 5 * 1024 * 1024)) { this.error = this.text('invalidFile'); return; }
      if (this.track && !/^[A-Za-z0-9][A-Za-z0-9 ._\-/]{0,199}$/.test(this.track)) { this.error = this.text('invalidTrack'); return; }
      if (this.date && !this.track) { this.error = this.text('dateNeedsTrack'); return; }
      if (this.track && !this.date) { this.error = this.text('dateRequired'); return; }
      if (this.track && this.isFullyShipped === null) { this.error = this.text('fullRequired'); return; }
      if (!this.requestId) this.requestId = this.newRequestId();
      const form = new FormData();
      form.append('request_id', this.requestId);
      if (this.file) form.append('proforma', this.file);
      if (this.amount) form.append('amount_cny', this.amount);
      if (this.track) form.append('track_number', this.track);
      if (this.date) form.append('shipment_date', this.date);
      if (this.track) form.append('is_fully_shipped', String(this.isFullyShipped));
      this.sending = true;
      try {
        await publicApi.post('/api/public/supplier-upload/', form, { headers: this.headers(), timeout: 90000 });
        this.success = true; this.file = null; this.amount = ''; this.track = ''; this.date = ''; this.isFullyShipped = null; this.requestId = '';
        if (this.$refs.fileInput) this.$refs.fileInput.value = '';
      } catch (error) {
        const status = error.response?.status;
        if (status === 404) this.unavailable = true;
        this.error = this.text(status === 503 ? 'scanning' : status === 429 ? 'throttled' : error.response?.data?.proforma ? 'rejected' : error.response?.data?.is_fully_shipped ? 'fullRequired' : this.track && !this.date ? 'dateRequired' : 'failed');
      } finally { this.sending = false; }
    },
  },
};
</script>

<style scoped>
.supplier-upload { max-width: 620px; }
</style>
