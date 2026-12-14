<template>
  <div class="col-12 border-top pt-3">
    <h6>{{ $t('Counterparty documents') }}</h6>
    <div v-if="!counterpartyId" class="small text-muted">{{ $t('First save the counterparty, then add documents and deposits.') }}</div>
    <template v-else>
      <div v-if="error" class="alert alert-danger py-2">{{ error }}</div>
      <div v-for="document in documents" :key="document.id" class="d-flex gap-2 align-items-center mb-2">
        <button type="button" class="btn btn-link p-0 text-start" @click="download(document)">{{ document.original_name }}</button>
        <small class="text-muted">{{ new Date(document.uploaded_at).toLocaleDateString() }} · {{ $auditActor(document.uploaded_by) }}</small>
        <button v-if="canManage" type="button" class="btn btn-sm btn-outline-danger ms-auto" :disabled="busy" @click="remove(document)">{{ $t('Delete') }}</button>
      </div>
      <div v-if="!documents.length" class="small text-muted mb-2">{{ $t('No documents yet.') }}</div>
      <div v-if="canManage" class="row g-2">
        <div class="col-12"><HelpHint :caption="$t('Counterparty documents')" :content="$t('Up to 5 MB')" /><input ref="files" type="file" multiple accept=".pdf,.xlsx,.xls,.png,.jpg,.jpeg" class="form-control form-control-sm" :disabled="busy" @change="upload" /></div>
      </div>
      <div v-if="canViewDeposit" class="border-top mt-3 pt-3">
        <div v-if="isSupplier && isCustomer" class="d-flex align-items-baseline mb-2"><select v-model="account" class="form-select form-select-sm mb-2" :disabled="busy" :aria-label="$t('Deposit account')"><option value="supplier" :disabled="!hasPurchaseAccess">{{ $t('Supplier deposit') }}</option><option value="customer" :disabled="!hasSaleAccess">{{ $t('Customer deposit') }}</option></select><HelpHint hint="balances" /></div>
        <select v-if="deposit.available_currencies?.length > 1" v-model="selectedCurrency" class="form-select form-select-sm mb-2" :disabled="busy" :aria-label="$t('Currency')"><option v-for="code in deposit.available_currencies" :key="code" :value="code">{{ code }}</option></select>
        <h6>{{ $t('Deposit:') }} {{ deposit.balance }} {{ deposit.currency_code }} <HelpHint v-if="canManageDeposit" :caption="$t('Deposit:')" :content="$t('A positive amount tops up the deposit; a negative amount adjusts the balance.') + (account === 'supplier' ? ' ' + $t('Apply payments in the supplier order.') : '')" /></h6>
        <div v-for="(balance, currency) in deposit.other_balances" :key="currency" class="small text-muted">{{ $t('Balance in previous currency:') }} {{ balance }} {{ currency }}</div>
        <div v-if="canManageDeposit" class="row g-2 mb-2">
          <div class="col-md-3"><input ref="depositAmount" v-model="adjustment" type="number" step="0.01" class="form-control form-control-sm" :placeholder="`${$t('Amount')} ${deposit.currency_code}`" /></div>
          <div class="col-md-6"><input ref="depositReason" v-model="reason" maxlength="500" class="form-control form-control-sm" :placeholder="$t('Reason: opening balance, top-up, compensation…')" /></div>
          <div class="col-md-3"><button type="button" class="btn btn-sm btn-outline-primary" :disabled="busy || !Number(adjustment) || !reason.trim()" @click="adjust">{{ $t('Save entry') }}</button></div>
        </div>
        <div v-if="depositError" class="alert alert-warning py-2 small" role="alert">{{ $t(depositError) }}</div>
        <details><summary>{{ $t('Transaction history') }} ({{ deposit.entries.length }})</summary>
          <div class="table-responsive mt-2"><table class="table table-sm small"><thead><tr><th>{{ $t('Date') }}</th><th>{{ $t('Amount') }}</th><th>Основание</th><th>{{ $t('Order') }}</th><th>{{ $t('Recorded by') }}</th></tr></thead>
            <tbody><tr v-for="entry in deposit.entries" :key="entry.id"><td>{{ new Date(entry.created_at).toLocaleString() }}</td><td>{{ entry.amount }} {{ entry.currency_code }}</td><td>{{ entry.comment }}</td><td>{{ entry.order_number || '—' }}</td><td>{{ $auditActor(entry.created_by) }}</td></tr></tbody>
          </table></div>
        </details>
        <DepositOffsets ref="offsets" v-if="canOffset" :counterparty-id="counterpartyId" @changed="load(); $emit('changed')" />
      </div>
    </template>
  </div>
</template>

<script>
import { confirmDelete } from '../utils/confirmDelete';
import axios from '../axios';
import DepositOffsets from './DepositOffsets.vue';
import { hasPermission, accessState } from '../access';

export default {
  components: { DepositOffsets },
  props: { counterpartyId: Number, isSupplier: Boolean, isCustomer: {type:Boolean,default:true}, canManage: Boolean },
  emits: ['changed'],
  data() {return { selectedCurrency:'', account:this.isSupplier && (!this.isCustomer || hasPermission('pricing.purchase.view',accessState.user))?'supplier':'customer', documents: [], deposit: { balance: '0.00', currency_code: '', entries: [] }, adjustment: '', reason: '', depositError: '', busy: false, error: '', adjustmentRequest: null };},
  computed: {
    canOffset() { return this.isSupplier && this.isCustomer && this.canManage && this.hasPurchaseAccess && this.hasSaleAccess && hasPermission('pricing.purchase.manage',accessState.user); },
    hasPendingDeposit() { return String(this.adjustment).trim() !== '' || this.reason.trim() !== ''; },
    hasPurchaseAccess() {return hasPermission('pricing.purchase.view',accessState.user);},
    hasSaleAccess() {return hasPermission('pricing.sale.view',accessState.user);},
    canViewDeposit() { return hasPermission(this.account === 'supplier' ? 'pricing.purchase.view' : 'pricing.sale.view', accessState.user); },
    canManageDeposit() { return this.canManage && this.canViewDeposit && (this.account !== 'supplier' || hasPermission('pricing.purchase.manage', accessState.user)); },
    base() { return `/api/counterparties/${this.counterpartyId}/`; },
  },
  watch: {
    counterpartyId: { immediate: true, handler() { this.documents = []; this.deposit = { balance: '0.00', currency_code: '', entries: [] }; this.error = ''; this.adjustment = ''; this.reason = ''; this.adjustmentRequest = null; this.selectedCurrency=''; if (this.counterpartyId) this.load(); } },
    isSupplier() { this.account = this.isSupplier && (!this.isCustomer || this.hasPurchaseAccess)?'supplier':'customer'; if (this.counterpartyId) this.load(); },
    selectedCurrency(next,previous) { if(next && previous && next!==previous && this.counterpartyId) {this.adjustment='';this.reason='';this.adjustmentRequest=null;this.load();} },
    account() { this.selectedCurrency=''; this.deposit={balance:'0.00',currency_code:'',entries:[]};this.adjustment='';this.reason='';this.adjustmentRequest=null; if(this.counterpartyId) this.load(); },
  },
  methods: {
    depositWarning(message, field='depositReason') {
      this.depositError = message;
      this.$nextTick(() => {
        const input = this.$refs[field];
        input?.scrollIntoView({block:'center',behavior:'smooth'});
        input?.focus({preventScroll:true});
      });
      return false;
    },
    validatePendingDeposit() {
      if(this.busy) return this.depositWarning('Wait for the current operation to finish.');
      if(!this.hasPendingDeposit) return true;
      if(!Number.isFinite(Number(this.adjustment)) || !Number(this.adjustment)) return this.depositWarning('Enter a nonzero deposit amount.','depositAmount');
      if(!this.reason.trim()) return this.depositWarning('Enter a reason for the deposit.');
      this.depositError='';
      return true;
    },
    canClose() {
      if (this.$refs.offsets && !this.$refs.offsets.canClose()) return false;
      if(!this.validatePendingDeposit()) return false;
      if(this.hasPendingDeposit) return this.depositWarning('Save the deposit entry before closing the card.');
      return true;
    },
    async savePendingDeposit() {
      if (this.$refs.offsets && !this.$refs.offsets.canClose()) return false;
      if(!this.validatePendingDeposit()) return false;
      return this.hasPendingDeposit ? await this.adjust() : true;
    },
    fail(error) { this.error = Object.values(error.response?.data || {}).flat().join(' ') || 'Не удалось выполнить операцию.'; },
    async load() {
      const base = this.base;
      try {
        const documents = await axios.get(`${base}documents/`);
        if (base !== this.base) return;
        this.documents = documents.data;
        if (this.canViewDeposit) {
          const account = this.account, currency = this.selectedCurrency;
          const deposit = await axios.get(`${base}deposit/`,{params:{account,currency_code:currency || undefined}});
          if (base === this.base && account === this.account && currency === this.selectedCurrency) { this.deposit = deposit.data; this.selectedCurrency = deposit.data.currency_code; }
        }
      } catch (error) { this.fail(error); }
    },
    async upload(event) {
      const files = [...event.target.files]; this.busy = true; this.error = '';
      let uploaded = false;
      try {
        for (const file of files) {
          if (file.size > 5 * 1024 * 1024) throw new Error('Максимальный размер файла — 5 МБ.');
          const data = new FormData(); data.append('file', file);
          await axios.post(`${this.base}documents/`, data, { headers: { 'Content-Type': 'multipart/form-data' } });
          uploaded = true;
        }
      } catch (error) { if (error.response) this.fail(error); else this.error = error.message; }
      finally { event.target.value = ''; await this.load(); this.busy = false; if (uploaded) this.$emit('changed'); }
    },
    async download(document) {
      try {
        const { data } = await axios.get(`${this.base}documents/${document.id}/`, { responseType: 'blob' });
        const url = URL.createObjectURL(data); const link = window.document.createElement('a');
        link.href = url; link.download = document.original_name; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
      } catch (error) { this.fail(error); }
    },
    async remove(document) {
      if (!await confirmDelete(`${this.$t('Delete this document?')}\n«${document.original_name}»`)) return;
      this.busy = true; this.error = '';
      try { await axios.delete(`${this.base}documents/${document.id}/`); await this.load(); this.$emit('changed'); } catch (error) { this.fail(error); }
      finally { this.busy = false; }
    },
    async adjust() {
      if(!this.validatePendingDeposit()) return false;
      this.busy = true; this.error = '';
      const signature = JSON.stringify([this.account, this.selectedCurrency, this.adjustment, this.reason]);
      if (this.adjustmentRequest?.signature !== signature) this.adjustmentRequest = { signature, id: crypto.randomUUID() };
      try {
        const { data } = await axios.post(`${this.base}deposit/`, { amount: this.adjustment, comment: this.reason, request_id: this.adjustmentRequest.id },{params:{account:this.account,currency_code:this.selectedCurrency || undefined}});
        this.deposit = data; this.adjustment = ''; this.reason = ''; this.adjustmentRequest = null;
        this.depositError = '';
        this.$emit('changed');
        return true;
      } catch (error) { this.fail(error); return false; }
      finally { this.busy = false; }
    },
  },
};
</script>
