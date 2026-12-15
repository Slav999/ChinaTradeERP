<template>
  <div class="col-12 col-md-4"><div class="border rounded p-2 small">
    <strong>{{ $t('Deposit:') }} {{ plan.deposit_balance_cny || '0.00' }} {{ order.currency_code || 'CNY' }}</strong>
    <div class="text-muted">{{ $t('Applied at this stage:') }} {{ used.toFixed(2) }} {{ order.currency_code || 'CNY' }}</div>
    <div v-if="plan.completed?.[stage]" class="text-success mt-1">{{ $t('Payment stage settled.') }}</div>
    <template v-else-if="!cancelled">
      <div class="small mt-1">{{ $t('Amount to transfer:') }} {{ due.toFixed(2) }} {{ order.currency_code || 'CNY' }}</div>
      <div class="form-check mt-2"><input :id="`use-deposit-${order.id}`" v-model="enabled" class="form-check-input" type="checkbox" :disabled="disabled || busy || maxAmount <= 0" @change="amount = maxAmount.toFixed(2)" /><label class="form-check-label" :for="`use-deposit-${order.id}`">{{ $t('Use deposit') }} <HelpHint hint="supplier-credit" /></label></div>
      <div v-if="enabled" class="d-flex flex-wrap gap-2 align-items-center mt-2">
        <input v-model="amount" type="number" min="0.01" :max="maxAmount" step="0.01" class="form-control form-control-sm" style="max-width:160px" :disabled="disabled || busy" />
        <span>{{ $t('Amount to transfer:') }} {{ Math.max(0, due - Number(amount || 0)).toFixed(2) }} {{ order.currency_code || 'CNY' }}</span>
        <button type="button" class="btn btn-sm btn-outline-primary" :disabled="disabled || busy || !(Number(amount) > 0) || Number(amount) > maxAmount" @click="apply">{{ $t('Apply deposit') }}</button>
      </div>
    </template>
    <button v-if="cancelled && totalUsed > 0" type="button" class="btn btn-sm btn-outline-warning mt-2" :disabled="disabled || busy" @click="refund">{{ $t('Return') }} {{ totalUsed.toFixed(2) }} {{ order.currency_code || 'CNY' }} {{ $t('to deposit') }}</button>
    <HelpHint v-if="cancelled && totalUsed > 0" hint="return-credit" />
    <div v-if="error" class="alert alert-danger py-2 mt-2 mb-0">{{ error }}</div>
    <div v-if="plan.deposit_email" class="mt-2 small" :class="plan.deposit_email.status === 'sent' ? 'text-success' : 'text-muted'">
      {{ $t(emailLabel) }}
      <button v-if="['failed', 'uncertain', 'pending'].includes(plan.deposit_email.status)" type="button" class="btn btn-sm btn-link p-0 ms-1" :disabled="busy || disabled" @click="retryEmail">{{ $t('Retry sending') }}</button>
    </div>
  </div></div>
</template>

<script>
import { askAction, askReason } from '../utils/confirmDelete';
import axios from '../axios';
import { clearCacheByPrefix } from '../utils/pageCache';

export default {
  props: { order: Object, purpose: String, disabled: Boolean, dirty: Boolean, beforeApply: { type: Function, required: true } },
  emits: ['changed'],
  data: () => ({ enabled: false, amount: '', busy: false, error: '', pending: null }),
  computed: {
    plan() { return this.order.payment_plan || {}; },
    stage() { return Number(this.order.prepayment_amount_cny) > 0 ? this.purpose : 'full'; },
    used() { return Number(this.plan.deposit_used?.[this.stage] || 0); },
    totalUsed() { return Object.values(this.plan.deposit_used || {}).reduce((sum, value) => sum + Number(value), 0); },
    cancelled() { return this.order.status?.code === 'cancelled'; },
    due() {
      if (!this.dirty && this.plan.stage_due?.[this.stage] != null) return Math.max(0, Number(this.plan.stage_due[this.stage]));
      const target = this.stage === 'prepayment' ? Number(this.order.prepayment_amount_cny) : Number(this.order.amount_cny);
      const advance = this.stage === 'balance' ? Number(this.plan.received_prepayment_cny || 0) : 0;
      const cash = this.plan.deposit_refunded ? Number(this.plan.cash_received?.[this.stage] || 0) : 0;
      return Math.max(0, target - advance - this.used - cash);
    },
    maxAmount() { return Math.max(0, Math.min(this.due, Number(this.plan.deposit_balance_cny || 0))); },
    emailLabel() {
      const status = this.plan.deposit_email?.status;
      return { sent: 'Поставщику отправлено письмо об оплате депозитом.', pending: 'Письмо ожидает отправки.', sending: 'Письмо отправляется…', failed: 'Не удалось отправить письмо поставщику.', uncertain: 'Доставка письма не подтверждена. Перед повтором проверьте отправку.', cancelled: 'Отправка отменена: заказ отменён или депозит возвращён.' }[status] || '';
    },
  },
  watch: { stage() { this.enabled = false; this.amount = ''; this.error = ''; } },
  methods: {
    fail(error) { this.error = Object.values(error.response?.data || {}).flat().join(' ') || error.message || 'Не удалось выполнить операцию.'; },
    async apply() {
      if (!await askAction(`Зачесть ${this.amount} ${this.order.currency_code || 'CNY'} с депозита? Заказ сохранится, поставщику будет отправлено письмо.`)) return;
      this.busy = true; this.error = '';
      const amount = this.amount;
      try {
        const saved = await this.beforeApply();
        if (!saved) throw new Error('Не удалось сохранить заказ. Депозит не списан.');
        const signature = JSON.stringify([this.order.id, this.stage, amount]);
        if (this.pending?.signature !== signature) this.pending = { signature, id: crypto.randomUUID() };
        await axios.post(`/api/supplier-order/${this.order.id}/deposit/`, { purpose: this.stage, amount_cny: amount, request_id: this.pending.id });
        this.pending = null; this.enabled = false; this.amount = ''; clearCacheByPrefix('supplier-orders:'); this.$emit('changed');
      } catch (error) { this.fail(error); }
      finally { this.busy = false; }
    },
    async retryEmail() {
      const uncertain = this.plan.deposit_email.status === 'uncertain';
      if (uncertain && !await askAction('Письмо могло быть доставлено. Всё равно отправить повторно?')) return;
      this.busy = true; this.error = '';
      try {
        await axios.post(`/api/supplier-order/${this.order.id}/deposit-email/${this.plan.deposit_email.id}/retry/`, { confirm_resend: uncertain });
        this.$emit('changed');
      } catch (error) { this.fail(error); }
      finally { this.busy = false; }
    },
    async refund() {
      const comment = await askReason('Основание возврата депозита (после подтверждения поставщиком):');
      if (!comment?.trim()) return;
      this.busy = true; this.error = '';
      try { await axios.post(`/api/supplier-order/${this.order.id}/deposit/refund/`, { comment }); clearCacheByPrefix('supplier-orders:'); this.$emit('changed'); }
      catch (error) { this.fail(error); }
      finally { this.busy = false; }
    },
  },
};
</script>
