<template>
  <main class="container py-4 logistics-upload" data-i18n-skip>
    <div class="d-flex justify-content-end mb-3">
      <select v-model="language" class="form-select form-select-sm w-auto" aria-label="Language">
        <option value="zh">中文</option><option value="en">English</option><option value="ru">Русский</option>
      </select>
    </div>
    <div class="card shadow-sm"><div class="card-body p-3 p-sm-4">
      <h1 class="h4">{{ text('title') }}</h1>
      <p v-if="loading" role="status">{{ text('loading') }}</p>
      <div v-else-if="unavailable" class="alert alert-secondary">{{ text('unavailable') }}</div>
      <form v-else @submit.prevent="submit">
        <p class="small text-muted">{{ text('intro') }}</p>
        <div v-if="success" class="alert alert-success" role="status">{{ text('success') }}</div>
        <div v-if="errorKey" class="alert alert-danger" role="alert">{{ text(errorKey) }}</div>
        <fieldset :disabled="sending">
          <label for="waybill" class="form-label">{{ text('waybill') }}<span class="required-marker" aria-hidden="true">*</span></label>
          <input id="waybill" v-model.trim="waybill" class="form-control form-control-sm mb-3" maxlength="100" required @input="changed" />
          <label for="departure" class="form-label">{{ text('date') }}<span class="required-marker" aria-hidden="true">*</span></label>
          <input id="departure" v-model="departure" type="date" class="form-control form-control-sm mb-3" required @input="changed" />
          <label for="kind" class="form-label">{{ text('kind') }}</label>
          <select id="kind" v-model="kind" class="form-select form-select-sm mb-3" @change="resetFile">
            <option value="tracks">{{ text('tracks') }}</option><option value="invoice">{{ text('invoice') }}</option>
          </select>
          <div v-if="kind === 'tracks'" class="small mb-3">
            <p class="mb-1">{{ text('column') }}</p>
            <button type="button" class="btn btn-link btn-sm p-0" @click="downloadTemplate">{{ text('template') }}</button>
          </div>
          <label for="document" class="form-label">{{ text('file') }} <HelpHint :caption="text('file')" :content="text('limit')" /><span class="required-marker" aria-hidden="true">*</span></label>
          <input id="document" ref="fileInput" type="file" class="form-control form-control-sm" required
            :accept="kind === 'tracks' ? '.xlsx' : '.pdf,.xlsx,.xls,.png,.jpg,.jpeg'"
            @change="file = $event.target.files[0] || null; changed()" />
          <button type="submit" class="btn btn-primary w-100" :disabled="!file">{{ text(sending ? 'sending' : 'send') }}</button>
        </fieldset>
      </form>
    </div></div>
  </main>
</template>

<script>
import axios from 'axios';
import api from '../axios';
const publicApi = axios.create({baseURL:api.defaults.baseURL, withCredentials:false});
const messages = {
  ru: {title:'Документы от логистов', loading:'Загрузка…', unavailable:'Ссылка недоступна. Свяжитесь с менеджером.',
    intro:'Сначала загрузите Excel с треками отправленного груза. Позже по этой же ссылке загрузите накладную к этой партии.',
    waybill:'Номер накладной', date:'Дата выхода из Китая', kind:'Тип документа', tracks:'Excel со списком треков', invoice:'Накладная / документ с расчётом',
    column:'Колонка A — только треки, по одному в строке.',
    template:'Скачать шаблон Excel', file:'Файл', limit:'До 5 МБ',
    send:'Отправить', sending:'Сохранение…', success:'Документ получен. Спасибо. Позже здесь можно загрузить накладную.',
    invalid:'Проверьте формат и размер файла.', rejected:'Проверьте файл и данные. Для списка используйте шаблон; для накладной — прежний номер и дату. Если данные уже отправлялись, уточните их у менеджера.',
    failed:'Не удалось отправить документ. Попробуйте ещё раз.', scanning:'Проверка файлов временно недоступна. Попробуйте позже.', throttled:'Слишком много запросов. Попробуйте позже.'},
  en: {title:'Logistics documents', loading:'Loading…', unavailable:'This link is unavailable. Contact the manager.',
    intro:'First upload the tracking spreadsheet for goods dispatched from China. Later use this same link to upload the waybill for this shipment.',
    waybill:'Waybill number', date:'Departure date from China', kind:'Document type', tracks:'Tracking spreadsheet', invoice:'Waybill / cost document',
    column:'Column A: tracking numbers only, one per row.',
    template:'Download Excel template', file:'File', limit:'Up to 5 MB',
    send:'Submit', sending:'Saving…', success:'Document received. Thank you. You can upload the invoice here later.',
    invalid:'Check the file format and size.', rejected:'Check the document and details. Use the template for tracks; use the original number and date for the invoice. Contact the manager to correct previously submitted details.',
    failed:'Unable to submit. Please try again.', scanning:'File scanning is temporarily unavailable. Try again later.', throttled:'Too many requests. Try again later.'},
  zh: {title:'物流单据', loading:'加载中…', unavailable:'此链接不可用，请联系负责人。',
    intro:'请先上传已从中国发出的货物快递单号表。之后可通过同一链接上传该批货物的物流单据。',
    waybill:'物流单号', date:'离开中国日期', kind:'文件类型', tracks:'快递单号 Excel 表', invoice:'物流单据 / 费用明细',
    column:'A 列仅填写快递单号，每行一个。',
    template:'下载 Excel 模板', file:'文件', limit:'最大 5 MB',
    send:'提交', sending:'正在保存…', success:'已收到文件，谢谢。之后可在此上传物流单据。',
    invalid:'请检查文件格式和大小。', rejected:'请检查文件和信息。单号表请使用模板；物流单据请填写原物流单号及日期。如需修改已提交信息，请联系负责人。',
    failed:'提交失败，请重试。', scanning:'文件安全检查暂不可用，请稍后重试。', throttled:'请求过于频繁，请稍后重试。'},
};
export default {
  data() { return {language:'zh',
    token:'', loading:true, unavailable:false, waybill:'', departure:'', kind:'tracks', file:null, sending:false, success:false, errorKey:'', requestId:''}; },
  async mounted() {
    this.portalMeta = [['robots','noindex, nofollow, noarchive'],['referrer','no-referrer']].map(([name,content])=>{
      const element=document.createElement('meta'); element.name=name; element.content=content; document.head.appendChild(element); return element;
    });
    this.token = new URLSearchParams(window.location.hash.slice(1)).get('token') || '';
    try {
      if (!/^[A-Za-z0-9_-]{43}$/.test(this.token)) throw new Error();
      await publicApi.get('/api/public/logistics-upload/', {headers:this.headers()});
    } catch { this.unavailable=true; }
    finally { this.loading=false; }
  },
  beforeUnmount() { this.portalMeta?.forEach(element=>element.remove()); },
  methods: {
    text(key) { return messages[this.language][key]; },
    headers() { return {Authorization:`Logistics ${this.token}`}; },
    changed() { this.requestId=''; this.success=false; this.errorKey=''; },
    resetFile() { this.file=null; if(this.$refs.fileInput) this.$refs.fileInput.value=''; this.changed(); },
    async downloadTemplate() {
      try {
        const {data}=await publicApi.get('/api/public/logistics-upload/template/', {headers:this.headers(),responseType:'blob'});
        const url=URL.createObjectURL(data); const anchor=document.createElement('a'); anchor.href=url; anchor.download='tracking_template.xlsx';
        document.body.appendChild(anchor); anchor.click(); anchor.remove(); window.setTimeout(()=>URL.revokeObjectURL(url),1000);
      } catch { this.errorKey='failed'; }
    },
    newRequestId() {
      const bytes=crypto.getRandomValues(new Uint8Array(16)); bytes[6]=(bytes[6]&15)|64; bytes[8]=(bytes[8]&63)|128;
      const hex=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
      return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;
    },
    async submit() {
      if(this.sending) return;
      this.errorKey=''; this.success=false;
      const valid=this.kind==='tracks' ? /\.xlsx$/i : /\.(pdf|xlsx?|png|jpe?g)$/i;
      if(!this.file || !valid.test(this.file.name) || !this.file.size || this.file.size>5*1024*1024) { this.errorKey='invalid'; return; }
      if(!this.requestId) this.requestId=this.newRequestId();
      const form=new FormData();
      for(const [key,value] of Object.entries({request_id:this.requestId,waybill:this.waybill,departure_date:this.departure,kind:this.kind,document:this.file})) form.append(key,value);
      this.sending=true;
      try {
        await publicApi.post('/api/public/logistics-upload/', form, {headers:this.headers(),timeout:90000});
        this.resetFile(); this.success=true;
      } catch(error) {
        const status=error.response?.status;
        if(status===404) this.unavailable=true;
        this.errorKey=status===503?'scanning':status===429?'throttled':status===400?'rejected':'failed';
      } finally { this.sending=false; }
    },
  },
};
</script>
<style scoped>.logistics-upload { max-width:640px; }</style>
