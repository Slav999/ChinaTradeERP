<template>
  <div ref="root" class="customer-payments">
    <button type="button" class="btn" :class="statusClass" :aria-expanded="open" :disabled="disabled" @click="toggle">
      <span><i class="bi bi-wallet2 me-1" aria-hidden="true"></i>{{ $t(statusLabel) }}</span><span v-if="summary?.status === 'partial'" class="payment-status-balance">{{ $t('Remaining to pay') }}: {{ money(summary.balance) }}</span>
    </button>
    <Teleport to="body">
    <section v-if="open" ref="panel" class="payment-panel shadow" :style="panelStyle" :aria-label="$t('Order payment')">
      <div class="d-flex justify-content-between align-items-center mb-3">
        <strong>{{ $t('Order payment') }}</strong><button type="button" class="btn-close" :aria-label="$t('Close')" @click="open = false"></button>
      </div>
      <div v-if="loading" class="text-muted">{{ $t('Loading...') }}</div>
      <template v-if="summary">
        <div class="payment-totals mb-2">
          <span>{{ $t(Number(summary.compensation_total) > 0 ? 'After compensation' : 'Order total') }}<strong>{{ money(summary.total) }}</strong></span>
          <span>{{ $t('Paid') }}<strong>{{ money(summary.paid) }}</strong></span>
          <span>{{ $t('Remaining to pay') }}<strong>{{ money(summary.balance) }}</strong></span>
        </div>
        <div v-if="Number(summary.compensation_total) > 0" class="small text-muted mb-2">{{ $t('Original order total') }}: {{ money(summary.original_total) }} · {{ $t('Compensations') }}: {{ money(summary.compensation_total) }}</div>
        <div class="small text-muted mb-3">{{ $t('Customer deposit') }}: {{ money(summary.deposit_balance) }}</div>
        <div v-for="credit in automaticCredits" :key="credit.id" class="alert alert-success py-2 small" role="status">
          {{ $t('Overpayment credited to deposit') }}: {{ money(-Number(credit.amount)) }}
          <button v-if="canManage" type="button" class="btn btn-link btn-sm p-0 ms-2" :disabled="busy || disabled" @click="undoAutoCredit(credit)">{{ $t('Do not credit to deposit') }}</button>
        </div>
        <div v-if="Number(summary.overpayment) > 0" class="alert alert-info py-2 small">
          {{ $t('Overpayment') }}: {{ money(summary.overpayment) }}
          <button v-if="canManage" type="button" class="btn btn-link btn-sm p-0 ms-2" :disabled="busy || disabled" @click="allocateOverpayment">{{ $t('Transfer to deposit') }}</button> <HelpHint hint="overpayment" />
        </div>
        <div v-if="cancelled && Number(summary.paid) > 0" class="alert alert-warning py-2 small">{{ $t('Order cancelled. Return the applied deposit or record a refund.') }}</div>
        <div v-if="canManage" class="d-flex flex-wrap gap-2 mb-3">
          <button v-if="!cancelled" type="button" class="btn btn-sm btn-outline-primary" @click="choose('payment')">{{ $t('Add payment') }}</button>
          <button v-if="!cancelled && Number(summary.deposit_balance) > 0 && Number(summary.balance) > 0" type="button" class="btn btn-sm btn-outline-primary" @click="choose('deposit')">{{ $t('Use customer deposit') }}</button> <HelpHint v-if="!cancelled && Number(summary.deposit_balance) > 0 && Number(summary.balance) > 0" hint="customer-credit" />
          <button v-if="Number(summary.paid) > 0" type="button" class="btn btn-sm btn-outline-secondary" @click="choose('refund')">{{ $t('Record refund') }}</button>
          <button v-if="Number(summary.paid) > 0 && Number(summary.total) > 0" type="button" class="btn btn-sm btn-outline-secondary" @click="choose('compensation')">{{ $t('Defect compensation') }}</button>
          <button v-if="cancelled && Number(summary.paid) > 0" type="button" class="btn btn-sm btn-outline-secondary" @click="choose('to_deposit', summary.paid)">{{ $t('Transfer to deposit') }}</button>
        </div>
        <form v-if="mode && mode !== 'reverse' && canManage" class="border rounded p-2 mb-3" @submit.prevent="submit">
          <strong class="small">{{ $t(modeLabel) }}</strong> <HelpHint v-if="mode === 'refund'" :caption="$t(modeLabel)" :content="$t('For defective goods, use compensation to reduce the order value along with the refund.')" /> <HelpHint v-if="mode === 'compensation'" :caption="$t(modeLabel)" :content="$t('Reduces the order value and records a refund or deposit credit without creating a new debt.')" />
          <div v-if="dirty" class="small text-muted mt-1">{{ $t('Order changes will be saved with this operation.') }}</div>
          <div class="row g-2 mt-1">
            <div v-if="mode !== 'reverse'" class="col-6">
              <label class="form-label">{{ $t('Amount') }} <span class="required-marker">*</span></label>
              <input v-model="amount" type="number" min="0.01" step="0.01" required class="form-control money-input" :disabled="busy" />
            </div>
            <div class="col-6">
              <label class="form-label">{{ $t('Payment date') }} <span class="required-marker">*</span></label>
              <input v-model="date" type="date" required class="form-control" :disabled="busy" />
            </div>
            <div v-if="['payment','refund','compensation'].includes(mode)" class="col-12">
              <label class="form-label">{{ $t('Payment method') }}</label>
              <select v-model="method" class="form-select" :disabled="busy"><option value="bank">{{ $t('Bank transfer') }}</option><option value="cash">{{ $t('Cash') }}</option><option v-if="mode === 'compensation'" value="deposit">{{ $t('Transfer to deposit') }}</option></select>
            </div>
            <div v-if="['payment','refund','compensation'].includes(mode)" class="col-12">
              <label class="form-label">{{ $t('Payment documents') }} <HelpHint :caption="$t('Payment documents')" :content="$t('Up to 5 MB')" /> <span v-if="method === 'bank'" class="required-marker">*</span></label>
              <input :key="fileKey" type="file" multiple accept=".pdf,.png,.jpg,.jpeg" class="form-control" :required="method === 'bank'" :disabled="busy" @change="files = Array.from($event.target.files)" />
            </div>
            <div class="col-12">
              <label class="form-label">{{ $t(reasonRequired ? 'Reason' : 'Comment') }} <span v-if="reasonRequired" class="required-marker">*</span></label>
              <input v-model="comment" maxlength="500" class="form-control" :required="reasonRequired" :disabled="busy" />
            </div>
          </div>
          <div class="d-flex gap-2 mt-2"><button type="submit" class="btn btn-primary btn-sm" :disabled="busy || disabled">{{ $t(busy ? 'Saving...' : 'Save') }}</button><button type="button" class="btn btn-outline-secondary btn-sm" :disabled="busy" @click="mode = ''">{{ $t('Cancel') }}</button></div>
        </form>
        <div v-if="!operations.length" class="small text-muted">{{ $t('No payment operations yet.') }}</div>
        <div v-for="operation in operations" :key="operation.id" :data-operation-id="operation.id" class="payment-operation border-top py-2">
          <div class="d-flex align-items-start justify-content-between gap-2">
            <div class="small"><strong>{{ $t(operationLabel(operation)) }}</strong> · {{ operation.payment_date }}<br><span data-i18n-skip>{{ operation.created_by }}</span></div>
            <strong class="small text-nowrap" :class="{'text-muted':operation.reversed}">{{ money(operation.amount) }}</strong>
          </div>
          <div v-if="operation.comment && !operation.auto_credit_for" class="small text-muted text-break" data-i18n-skip>{{ operation.comment }}</div>
          <small v-if="operation.reversed" class="text-muted">{{ $t('Operation reversed') }}</small>
          <button v-else-if="canManage && operation.kind !== 'reversal'" type="button" class="btn btn-link btn-sm p-0" :disabled="busy" @click="reverse(operation)">{{ $t(operation.kind === 'deposit' ? 'Return deposit' : 'Reverse operation') }}</button>
          <form v-if="canManage && mode === 'reverse' && original === operation.id" class="border rounded p-2 mt-2" @submit.prevent="submit">
            <div class="row g-2">
              <div class="col-sm-5"><label class="form-label">{{ $t('Payment date') }}</label><input v-model="date" type="date" required class="form-control" :disabled="busy" /></div>
              <div class="col-sm-7"><label class="form-label">{{ $t('Reason') }} <span class="required-marker">*</span></label><input v-model="comment" required maxlength="500" class="form-control" :disabled="busy" /></div>
            </div>
            <div v-if="error" class="alert alert-danger py-2 mt-2 mb-0 small" role="alert">{{ $t(error) }}</div>
            <div class="d-flex gap-2 mt-2"><button type="submit" class="btn btn-primary btn-sm" :disabled="busy || disabled">{{ $t(busy ? 'Saving...' : 'Save') }}</button><button type="button" class="btn btn-outline-secondary btn-sm" :disabled="busy" @click="mode = ''">{{ $t('Cancel') }}</button></div>
          </form>
        </div>
      </template>
      <div v-if="error && mode !== 'reverse'" class="alert alert-danger py-2 mt-2 mb-0 small" role="alert">{{ $t(error) }}</div>
    </section>
    </Teleport>
  </div>
</template>

<script>
import axios from '../axios';
import { clearCacheByPrefix } from '../utils/pageCache';
import { floatingPanelPosition } from '../utils/floatingPanel';

const localDate = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
};

export default {
  props: { orderId: {type:Number,required:true}, revision: String, canManage:Boolean, disabled:Boolean, dirty:Boolean, cancelled:Boolean, beforeRecord: {type:Function,required:true} },
  emits: ['changed'],
  data: () => ({open:false,panelStyle:{},summary:null,operations:[],loading:false,loadSequence:0,busy:false,error:'',mode:'',amount:'',method:'bank',date:localDate(),comment:'',files:[],fileKey:0,original:null,pending:null}),
  computed: {
    automaticCredits() {return this.operations.filter(op=>op.auto_credit_for && !op.reversed);},
    statusLabel() {
      if(Number(this.summary?.compensation_total)>0 && Number(this.summary?.total)===0) return 'Fully compensated';
      return this.summary ? {unpaid:'Not paid',partial:'Partially paid',paid:'Paid'}[this.summary.status] : 'Order payment';
    },
    statusClass() { return {unpaid:'btn-outline-secondary',partial:'btn-outline-warning',paid:'btn-outline-success'}[this.summary?.status] || 'btn-outline-secondary'; },
    modeLabel() { return {payment:'Add payment',deposit:'Use customer deposit',refund:'Record refund',to_deposit:'Transfer to deposit',reverse:'Reverse operation',compensation:'Defect compensation'}[this.mode]; },
    reasonRequired() { return ['reverse','refund','to_deposit','compensation'].includes(this.mode); },
  },
  watch: {
    open(value) {if(value) this.$nextTick(this.positionPanel);},
    orderId: {immediate:true,handler() {this.summary=null;this.operations=[];this.mode='';this.open=false;this.load();}},
    revision() {this.load();},
  },
  mounted() { document.addEventListener('pointerdown', this.outside); document.addEventListener('keydown', this.keydown); window.addEventListener('resize',this.positionPanel); window.addEventListener('scroll',this.positionPanel,true); },
  beforeUnmount() { document.removeEventListener('pointerdown', this.outside); document.removeEventListener('keydown', this.keydown); window.removeEventListener('resize',this.positionPanel); window.removeEventListener('scroll',this.positionPanel,true); },
  methods: {
    toggle() {this.open=!this.open;if(this.open) this.load();},
    positionPanel() {if(this.open && this.$refs.root) this.panelStyle=floatingPanelPosition(this.$refs.root.getBoundingClientRect(),window.innerWidth,window.innerHeight);},
    outside(e) {if (!this.$refs.root?.contains(e.target) && !this.$refs.panel?.contains(e.target)) this.open=false;},
    keydown(e) {if(e.key==='Escape') this.open=false;},
    money(value) {return `${Number(value||0).toLocaleString(undefined,{maximumFractionDigits:2})} ${this.summary?.currency_code||''}`;},
    operationLabel(op) {return op.auto_credit_for?'Overpayment credited to deposit':{payment:op.method==='cash'?'Cash payment':'Bank payment',deposit:'Customer deposit applied',refund:'Refund',to_deposit:'Transferred to deposit',reversal:'Operation reversal',compensation:op.method==='deposit'?'Compensation to deposit':op.method==='cash'?'Cash compensation':'Bank compensation'}[op.kind];},
    fail(e) {this.error=Object.values(e.response?.data||{}).flat().join(' ')||e.message||'Unable to save payment.';},
    async load() {
      const id=this.orderId, sequence=++this.loadSequence; this.loading=true;
      try { const {data}=await axios.get(`/api/customer-order/${id}/payments/`); if(id===this.orderId && sequence===this.loadSequence) {this.summary=data.summary;this.operations=data.operations;} }
      catch(e) {if(id===this.orderId && sequence===this.loadSequence) this.fail(e);}
      finally {if(sequence===this.loadSequence) this.loading=false;}
    },
    choose(mode, amount) {
      if(this.busy || this.disabled) return;
      this.mode=mode;this.amount=amount ?? (mode==='deposit'?Math.min(Number(this.summary.balance),Number(this.summary.deposit_balance)):mode==='payment'?this.summary.balance:'');
      this.comment='';this.files=[];this.fileKey++;this.original=null;this.pending=null;this.error='';this.date=localDate();
      if(mode === 'compensation') {this.amount='';this.method='bank';}
      else if(this.method === 'deposit') this.method='bank';
    },
    reverse(operation) {
      if(this.busy || this.disabled) return;
      this.choose('reverse');this.original=operation.id;
      this.$nextTick?.(()=>this.$refs.panel?.querySelector(`[data-operation-id="${operation.id}"]`)?.scrollIntoView({block:'nearest',behavior:'smooth'}));
    },
    async undoAutoCredit(operation) {
      if(this.busy || this.disabled) return;
      this.reverse(operation);this.comment=this.$t('Do not credit to deposit');await this.submit();
    },
    async allocateOverpayment() {
      if(this.busy || this.disabled) return;
      this.choose('to_deposit',this.summary.overpayment);this.comment=this.$t('Overpayment');await this.submit();
    },
    async submit() {
      if(this.busy) return;
      this.busy=true;this.error='';
      try {
        if(!await this.beforeRecord()) throw new Error('Unable to save order.');
        const values={action:this.mode,method:this.method,payment_date:this.date,comment:this.comment};
        if(this.mode==='reverse') values.original_id=this.original; else values.amount=this.amount;
        const signature=JSON.stringify([values,this.files.map(f=>[f.name,f.size,f.lastModified])]);
        if(this.pending?.signature!==signature) this.pending={signature,id:crypto.randomUUID()};
        const form=new FormData(); Object.entries({...values,request_id:this.pending.id}).forEach(([k,v])=>form.append(k,v));
        this.files.forEach(f=>form.append('files',f));
        const {data}=await axios.post(`/api/customer-order/${this.orderId}/payments/`,form,{headers:{'Content-Type':'multipart/form-data'}});
        this.loadSequence++;this.loading=false;
        this.summary=data.summary;this.operations=data.operations;this.mode='';this.files=[];this.pending=null;
        clearCacheByPrefix('customer-orders:');this.$emit('changed');
      } catch(e) {this.fail(e);} finally {this.busy=false;}
    },
  },
};
</script>

<style scoped>
.customer-payments { position:relative; max-width:100%; }
.customer-payments > .btn { max-width:100%; white-space:normal; overflow-wrap:anywhere; text-align:left; }
.payment-status-balance { display:block; margin-top:2px; font-size:.78rem; }
.payment-panel { position:fixed; z-index:1050; width:480px; max-width:calc(100vw - 24px); overflow-y:auto; padding:16px; border:1px solid var(--bs-border-color); border-radius:10px; background:var(--bs-body-bg); text-align:left; }
.payment-totals { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:10px; font-size:.8rem; }
.payment-totals strong { display:block; margin-top:3px; }
</style>
