<template>
  <div class="container mt-4">
    <h1 class="mb-4">{{ $t(isSamples ? 'Samples and trips' : 'Supplier Orders') }}</h1>

    <!-- Search & Filters -->
    <div class="row mb-3 g-2 supplier-list-filters">
      <div :class="isSamples ? 'col-md-6' : 'col-md-4'">
        <input
            v-model.trim="searchQuery"
            @input="onFiltersChanged"
            type="text"
            class="form-control"
            :placeholder="$t(isSamples ? 'Search by SKU, order#, supplier, trip...' : 'Search by SKU, order#, supplier, track...')"
        />
      </div>
      <div class="col-md-2">
        <AutocompleteInput
            v-model.trim="filters.supplierQuery"
            @input="onFiltersChanged"
            :options="suppliers"
            :placeholder="$t('Supplier...')"
        />
      </div>
      <div v-if="!isSamples" class="col-md-2">
        <AutocompleteInput
            v-model.trim="filters.customerQuery"
            @input="onFiltersChanged"
            :options="customers"
            :placeholder="$t('Customer...')"
        />
      </div>
      <div class="col-md-2">
        <select v-model="filters.status" class="form-select" @change="onFiltersChanged">
          <option disabled value="">{{ $t('Select status...') }}</option>
          <option v-for="s in statuses" :key="s.id" :value="s.id">{{ s.name }}</option>
        </select>
      </div>
      <div class="col-md-2 d-flex align-items-end">
        <button class="btn btn-secondary btn-sm w-100" @click="resetFilters">{{ $t('Reset') }}</button>
      </div>
    </div>

    <div v-if="!isSamples" class="receipt-filter-row mb-3">
      <div class="receipt-date-group">
        <label class="small text-muted mb-0">{{ $t('Planned arrival') }}</label>
        <div class="receipt-range">
          <div class="input-group input-group-sm"><span class="input-group-text">{{ $t('From') }}</span>
          <input v-model="filters.receiptFrom" type="date" class="form-control" :aria-label="$t('Planned arrival from')" @change="receiptRangeChanged"></div>
          <div class="input-group input-group-sm"><span class="input-group-text">{{ $t('To') }}</span>
          <input v-model="filters.receiptTo" type="date" class="form-control" :aria-label="$t('Planned arrival to')" @change="receiptRangeChanged"></div>
          <button type="button" class="btn btn-outline-secondary btn-sm" :disabled="!filters.receiptFrom && !filters.receiptTo" :aria-label="$t('Clear date filter')" @click="clearReceiptFilter"><i class="bi bi-x-lg" aria-hidden="true"></i></button>
        </div>
      </div>
      <label v-if="canViewPurchasePrice" class="receipt-prepayment"><input v-model="filters.prepaidBalance" type="checkbox" class="form-check-input m-0" @change="onFiltersChanged">{{ $t('Prepaid orders with balance due') }}</label>
      <small v-if="invalidReceiptRange" class="receipt-range-error text-danger" role="alert">{{ $t('End date must not be earlier than start date.') }}</small>
    </div>

    <!-- Add Button -->
    <div class="d-flex flex-wrap justify-content-center gap-2 mb-3">
      <button v-if="canManageOrders" class="btn btn-primary btn-sm" @click="openModal"> {{ $t('+ Add Order') }} </button>
      <button v-if="!isSamples"
          class="btn btn-outline-secondary btn-sm d-inline-flex align-items-center"
          @click="exportOrders"
      >
        <i class="bi bi-download me-1"></i> {{ $t('Export orders') }} </button>
      <ImportPreviewButton @imported="fetchOrders()" v-if="canManageOrders && !isSamples" kind="supplier" size="sm" />
      <button v-if="canViewFinancialReports && !isSamples" class="btn btn-outline-primary btn-sm" :disabled="isLoading" @click="showAnalytics = true">{{ $t('Supplier analytics') }}</button>
      <span id="supplier_orders-columns" class="d-inline-flex"></span>
    </div>

    <OrderAnalyticsModal v-if="showAnalytics" kind="supplier" :options="suppliers" :initial-query="filters.supplierQuery" @close="showAnalytics = false" />

    <!-- Table -->
    <TableLayout compact :table-key="isSamples ? 'sample_orders' : 'supplier_orders'" :definitions="tableColumnDefinitions" toolbar-id="supplier_orders-columns">
      <template #default="{columns, desktop, columnsReady, shiftColumn, dragStart, drop, dragEnd}">
      <table class="table table-hover table-bordered align-middle">
        <thead class="table-light">
        <tr><template v-for="column in columns" :key="column.key">
<template v-if="column.key === 'number'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Order#') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'supplier'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Supplier') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'trip'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" v-if="isSamples"><div class="column-heading"><span class="column-heading-label">{{ $t('Trip / exhibition / meeting') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'customer'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" v-if="!isSamples"><div class="column-heading"><span class="column-heading-label">{{ $t('Customer') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'planned_receipt'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" v-if="!isSamples"><div class="column-heading"><span class="column-heading-label">{{ $t('Plan Receipt') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'shipment'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" v-if="!isSamples"><div class="column-heading"><span class="column-heading-label">{{ $t('Shipment') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'delivery'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Delivery') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'amount'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" v-if="canViewPurchasePrice"><div class="column-heading"><span class="column-heading-label">{{ $t('Amount') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'status'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Status') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'actions'"><th data-column="actions" :draggable="false" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd">{{ $t('Actions') }}</th></template>
<th v-if="column.key === 'track'" :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Tracking number') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th>
<th v-if="column.key === 'sent'" :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Sent at') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th>
<th v-if="column.key === 'balance'" :draggable="desktop" @dragstart="dragStart($event,column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Balance to pay') }}</span><ColumnMoveControls :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key,$event)" /></div></th>
</template></tr>
        </thead>
        <tbody>
        <tr
            v-for="item in orders"
            :class="{'last-opened-record': isLastOpened(item.id)}"
            :key="item.id"
            @click="editOrder(item)"
            style="cursor: pointer;"
        >
          <template v-for="column in columns" :key="column.key">
<template v-if="column.key === 'number'"><td>
            <div class="d-flex align-items-center gap-2">
              <span>№{{ item.order_number }}</span>
              <span
                  v-if="item.sent_at"
                  class="sent-badge"
                  :title="`Sent ${formatDateTime(item.sent_at)}`"
              >{{ $t('Sent') }}</span>
            </div>
            <small
                v-if="item.created_at"
                class="order-created-date"
                :class="{ 'previous-year-date': item.is_previous_year }"
            >{{ formatDate(item.created_at) }}</small>
          </td></template>
<template v-if="column.key === 'supplier'"><td>{{ item.supplier?.name || '—' }}</td></template>
<template v-if="column.key === 'trip'"><td v-if="isSamples">{{ item.trip_name || '—' }}</td></template>
<template v-if="column.key === 'customer'"><td v-if="!isSamples">{{ item.customer?.name || '—' }}</td></template>
<template v-if="column.key === 'planned_receipt'"><td v-if="!isSamples">{{ formatDate(item.planned_receipt_date) }}</td></template>
<template v-if="column.key === 'shipment'"><td v-if="!isSamples">{{ formatDate(item.shipment_date) }}</td></template>
<template v-if="column.key === 'delivery'"><td>{{ formatDate(item.delivery_date) }}</td></template>
<template v-if="column.key === 'amount'"><td v-if="canViewPurchasePrice">{{ item.amount_cny == null ? '—' : formatCardMoney(item.amount_cny, item.currency_code || 'CNY') }}</td></template>
<template v-if="column.key === 'status'"><td>
              <span
                  v-if="item.status"
                  class="badge rounded-pill"
                  :style="{ backgroundColor: item.status.color, color: '#fff' }"
              >{{ item.status.display_name || item.status.name }}</span>
            <span v-else class="text-muted">—</span>
          </td></template>
<template v-if="column.key === 'actions'"><td data-column="actions" @click.stop>
            <div class="d-flex flex-wrap align-items-center gap-1">
            <ChatShareButton type="supplier_order" :record-id="item.id" :title="`${isSamples ? 'Командировка / образцы' : $t('Supplier order')} №${item.order_number}`" class="me-1" compact />
            <button
                v-if="item.payment_details_qr"
                class="btn btn-sm btn-secondary me-1"
                @click="showQr(item.payment_details_qr)"
            >{{ $t('QR') }} </button>
            <button v-if="canManageOrders" class="btn btn-sm btn-danger" @click="deleteOrder(item.id)"> {{ $t('Delete') }} </button>
            </div>
          </td></template>
<td v-if="column.key === 'track'">{{ item.track_number || '—' }}</td>
<td v-if="column.key === 'sent'">{{ formatDate(item.sent_at) || '—' }}</td>
<td v-if="column.key === 'balance'">{{ formatCardMoney(item.balance_to_pay_cny,item.currency_code || 'CNY') }}</td>
</template>
</tr>
        <tr v-if="isLoading">
          <td :colspan="columns.length" class="text-center text-muted">{{ $t('Loading...') }}</td>
        </tr>
        <tr v-else-if="!orders.length">
          <td :colspan="columns.length" class="text-center text-muted">{{ $t('No orders yet.') }} <HelpNextStep v-if="canManageOrders" :topic="isSamples ? 'samples' : 'supplier'" /></td>
        </tr>
        </tbody>
      </table>

      </template>
      <template #mobile>
        <MobileRecordCard :class="{'last-opened-record': isLastOpened(item.id)}" v-for="item in orders" :key="item.id" :title="`${$t('Order')} №${item.order_number}`" :date="formatDate(item.created_at)" :subtitle="item.supplier?.name" :status="item.status" :amount="canViewPurchasePrice ? formatCardMoney(item.amount_cny, item.currency_code || 'CNY') : ''" @open="editOrder(item)">
          <template #actions><ChatShareButton type="supplier_order" :record-id="item.id" :title="`${isSamples ? 'Командировка / образцы' : $t('Supplier order')} №${item.order_number}`" class="me-1" compact />
            <button
                v-if="item.payment_details_qr"
                class="btn btn-sm btn-secondary me-1"
                @click="showQr(item.payment_details_qr)"
            >{{ $t('QR') }} </button>
            <button v-if="canManageOrders" class="btn btn-sm btn-danger" @click="deleteOrder(item.id)"> {{ $t('Delete') }} </button></template>
        </MobileRecordCard>
        <div v-if="isLoading" class="text-center text-muted py-3" role="status">{{ $t('Loading...') }}</div>
        <div v-else-if="!orders.length" class="text-center text-muted py-3">{{ $t('No orders yet.') }} <HelpNextStep v-if="canManageOrders" :topic="isSamples ? 'samples' : 'supplier'" /></div>
      </template>
    </TableLayout>

    <div class="d-flex justify-content-between align-items-center mt-3 mb-4" v-if="totalCount">
      <div class="text-muted small">
        {{ $t(`Showing ${pageStart}-${pageEnd} of ${totalCount}`) }}
      </div>
      <div class="btn-group">
        <button class="btn btn-outline-secondary btn-sm" :disabled="page <= 1 || isLoading" @click="changePage(page - 1)">
          {{ $t('Previous') }}
        </button>
        <button class="btn btn-outline-secondary btn-sm disabled">
          {{ $t(`Page ${page} / ${totalPages}`) }}
        </button>
        <button class="btn btn-outline-secondary btn-sm" :disabled="page >= totalPages || isLoading" @click="changePage(page + 1)">
          {{ $t('Next') }}
        </button>
      </div>
    </div>

    <!-- QR Preview Modal -->
    <div
        class="modal fade qr-modal"
        :class="{ show: !!qrModalUrl }"
        :style="qrModalUrl ? 'display: block;' : ''"
        tabindex="-1"
    >
      <div class="modal-dialog modal-dialog-centered qr-dialog">
        <transition name="modal-fade">
          <div class="modal-content" v-if="showQrContent && qrModalUrl">
            <div class="modal-header">
              <h6 class="modal-title">{{ $t('QR Code') }}</h6>
              <button type="button" class="btn-close" @click="closeQr"></button>
            </div>
            <div class="modal-body text-center">
              <div class="qr-modal-frame">
                <img :src="qrModalUrl" class="qr-modal-image" alt="QR code"/>
              </div>
            </div>
          </div>
        </transition>
      </div>
    </div>
    <div class="modal-backdrop fade qr-backdrop" :class="{ show: !!qrModalUrl }"></div>
  </div>
</template>

<script>
import { showNotice } from '../utils/confirmDelete';
import {useRoute} from 'vue-router';
import {useLastOpenedRecord} from '../composables/useLastOpenedRecord';
import ColumnMoveControls from '../components/ColumnMoveControls.vue';
import { formatCardMoney } from '../utils/cardMoney';
import MobileRecordCard from '../components/MobileRecordCard.vue';
import TableLayout from '../components/TableLayout.vue';
import { confirmDelete } from '../utils/confirmDelete';
import OrderAnalyticsModal from '../components/OrderAnalyticsModal.vue';
import axios from '../axios';
import ChatShareButton from '../components/ChatShareButton.vue';
import AutocompleteInput from '../components/AutocompleteInput.vue';
import { clearCacheByPrefix, getCachedJson, setCachedJson } from '../utils/pageCache';
import { accessState, hasPermission, PERMISSIONS } from '../access';
import {
  applyPaginatedData,
  changeTablePage,
  DEFAULT_PAGE_SIZE,
  getCachedTablePage,
  makeTableCacheKey,
  pageMeta,
  restoreTableStateSnapshot,
  saveTableStateSnapshot,
  setCachedTablePage,
} from '../utils/tablePage';

const TABLE_STATE_KEY = 'supplier-orders-table-state';

export default {
  setup() { const route=useRoute(); return useLastOpenedRecord(() => route.meta.samples ? 'samples-trips' : 'supplier-orders'); },
  name: 'SupplierOrdersPage',
  components: { ColumnMoveControls, MobileRecordCard, TableLayout, ChatShareButton, AutocompleteInput, OrderAnalyticsModal },
  data() {
    return {
      /* справочники */
      suppliers: [],
      customers: [],
      statuses: [],

      /* список заказов */
      orders: [],

      /* фильтрация */
      searchQuery: '',
      filters: { supplierQuery: '', customerQuery: '', status: '', prepaidBalance:false, receiptFrom:'', receiptTo:'' },
      page: 1,
      pageSize: DEFAULT_PAGE_SIZE,
      totalCount: 0,
      isLoading: false,
      searchTimer: null,
      showAnalytics: false,
      showQrContent: true,
      qrModalUrl: null,
    };
  },

  computed: {
    invalidReceiptRange() { return !!(this.filters.receiptFrom && this.filters.receiptTo && this.filters.receiptFrom > this.filters.receiptTo); },
    receiptDateFilter() { const date=this.$route.query.planned_receipt_date; return typeof date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(date) ? date : ''; },
    tableColumnDefinitions() { return [
      {key:'number',label:'Order#'},
      {key:'supplier',label:'Supplier'},
      {key:'trip',label:'Trip / exhibition / meeting',available:this.isSamples},
      {key:'customer',label:'Customer',available:!this.isSamples},
      {key:'planned_receipt',label:'Plan Receipt',available:!this.isSamples},
      {key:'shipment',label:'Shipment',available:!this.isSamples},
      {key:'delivery',label:'Delivery'},
      {key:'amount',label:'Amount',available:this.canViewPurchasePrice},
      {key:'balance',label:'Balance to pay',defaultVisible:false,available:this.canViewPurchasePrice},
      {key:'status',label:'Status'},
      {key:'actions',label:'Actions'},
      {key:'track',label:'Tracking number',defaultVisible:false},
      {key:'sent',label:'Sent at',defaultVisible:false}
    ]; },
    isSamples() { return !!this.$route.meta.samples; },
    sectionPath() { return this.isSamples ? '/samples-trips' : '/supplier-orders'; },
    tableStateKey() { return this.isSamples ? 'samples-trips-table-state' : TABLE_STATE_KEY; },
    canManageOrders() {
      return hasPermission(PERMISSIONS.SUPPLIER_ORDERS_MANAGE, accessState.user);
    },
    canViewPurchasePrice() {
      return hasPermission(PERMISSIONS.PURCHASE_PRICE_VIEW, accessState.user);
    },
    canViewFinancialReports() {
      return hasPermission(PERMISSIONS.FINANCIAL_REPORTS_VIEW, accessState.user);
    },
    orderTableColumnCount() {
      return (this.canViewPurchasePrice ? 9 : 8) - (this.isSamples ? 2 : 0);
    },
    highlightId() {
      return this.$route.query.highlight ? +this.$route.query.highlight : null;
    },
    totalPages() {
      return pageMeta(this.page, this.totalCount, this.pageSize).totalPages;
    },
    pageStart() {
      return pageMeta(this.page, this.totalCount, this.pageSize).pageStart;
    },
    pageEnd() {
      return pageMeta(this.page, this.totalCount, this.pageSize).pageEnd;
    },
  },

  watch: {
    '$route.query.planned_receipt_date'(date) { if (date) { this.prepareReceiptFilter(); this.fetchOrders(); } },
  },
  mounted() { window.addEventListener('order-receipt-filter', this.handleReceiptNotification); },
  beforeUnmount() { window.removeEventListener('order-receipt-filter', this.handleReceiptNotification); window.clearTimeout(this.searchTimer); },
  created() {
    this.restoreTableState();
    if (this.receiptDateFilter && (this.filters.receiptFrom !== this.receiptDateFilter || this.filters.receiptTo !== this.receiptDateFilter)) this.prepareReceiptFilter();
    this.fetchAux();
    this.fetchOrders({ useCache: true });
  },

  methods: {
    formatCardMoney,
    async exportOrders() {
      if (this.invalidReceiptRange) return;
      try {
        const res = await axios.get('/api/supplier-order/export/', {
          params: { ...this.orderQueryParams(), page: undefined, page_size: undefined },
          responseType: 'blob'
        });
        // создаём ссылку и кликаем для скачивания
        const url = window.URL.createObjectURL(new Blob([res.data]));
        const a = document.createElement('a');
        a.href = url;
        a.download = 'supplier_orders.xlsx';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        window.URL.revokeObjectURL(url);
      } catch (e) {
        console.error(e);
        showNotice('Unable to export orders.');
      }
    },
    /* --- API --- */
    async fetchAux() {
      try {
        const cachedSuppliers = getCachedJson('counterparty-options:supplier');
        const cachedCustomers = getCachedJson('counterparty-options:customer');
        const cachedStatuses = getCachedJson('supplier-order-statuses:v2');

        if (cachedSuppliers) this.suppliers = cachedSuppliers;
        if (cachedCustomers) this.customers = cachedCustomers;
        if (cachedStatuses) this.statuses = cachedStatuses;

        const requests = [];
        if (!cachedSuppliers) requests.push(axios.get('/api/counterparties/options/', { params: { role: 'supplier' } }));
        if (!cachedCustomers) requests.push(axios.get('/api/counterparties/options/', { params: { role: 'customer' } }));
        if (!cachedStatuses) requests.push(axios.get('/api/supplier-order-statuses/'));

        const responses = await Promise.all(requests);
        let idx = 0;
        if (!cachedSuppliers) {
          this.suppliers = responses[idx].data;
          setCachedJson('counterparty-options:supplier', this.suppliers);
          idx += 1;
        }
        if (!cachedCustomers) {
          this.customers = responses[idx].data;
          setCachedJson('counterparty-options:customer', this.customers);
          idx += 1;
        }
        if (!cachedStatuses) {
          this.statuses = responses[idx].data;
          setCachedJson('supplier-order-statuses:v2', this.statuses);
        }
      } catch (e) {
        console.error(e); showNotice('Unable to load reference data.');
      }
    },
    async fetchOrders({ useCache = false } = {}) {
      if (this.invalidReceiptRange) return;
      const cacheKey = this.ordersCacheKey();
      const cached = getCachedTablePage(cacheKey, useCache);
      if (cached) {
        this.applyOrdersResponse(cached);
      }

      this.isLoading = !cached;
      try {
        const res = await axios.get('/api/supplier-order/', {
          params: this.orderQueryParams()
        });
        setCachedTablePage(cacheKey, res.data);
        this.applyOrdersResponse(res.data);
      } catch (e) {
        console.error(e);
        showNotice('Unable to load orders');
      } finally {
        this.isLoading = false;
      }
    },

    /* --- утилиты --- */
    formatDate(v) { return v ? new Date(v).toLocaleDateString() : '—'; },
    formatDateTime(v) { return v ? new Date(v).toLocaleString() : '—'; },
    resetFilters() {

      this.searchQuery='';
      this.filters={ supplierQuery:'', customerQuery:'', status:'', prepaidBalance:false, receiptFrom:'', receiptTo:'' };
      this.page = 1;
      this.removeReceiptQuery();
      this.saveTableState();
      this.fetchOrders();
    },

    /* --- переходы --- */
    handleReceiptNotification(event) {
      if (event.detail?.path === this.$route.path && event.detail?.query?.planned_receipt_date === this.receiptDateFilter) {
        this.prepareReceiptFilter(); this.fetchOrders();
      }
    },
    prepareReceiptFilter() {
      window.clearTimeout(this.searchTimer); this.page=1; this.searchQuery='';
      this.filters={supplierQuery:'', customerQuery:'', status:'', prepaidBalance:false, receiptFrom:this.receiptDateFilter, receiptTo:this.receiptDateFilter};
      this.saveTableState();
    },
    removeReceiptQuery() { if (this.$route.query.planned_receipt_date) { const query={...this.$route.query}; delete query.planned_receipt_date; this.$router.replace({query}); } },
    receiptRangeChanged() { this.removeReceiptQuery(); this.page=1; this.saveTableState(); if (!this.invalidReceiptRange) this.fetchOrders(); },
    clearReceiptFilter() { this.filters.receiptFrom=''; this.filters.receiptTo=''; this.receiptRangeChanged(); },
    orderQueryParams() {
      return {
        is_sample: this.isSamples,
        page: this.page,
        page_size: this.pageSize,
        planned_receipt_from: this.filters.receiptFrom || undefined,
        planned_receipt_to: this.filters.receiptTo || undefined,
        search: this.searchQuery || undefined,
        supplier_query: this.filters.supplierQuery || undefined,
        customer_query: this.filters.customerQuery || undefined,
        status: this.filters.status || undefined,
        prepaid_balance: this.filters.prepaidBalance && this.canViewPurchasePrice ? '1' : undefined,
      };
    },
    ordersCacheKey() {
      return makeTableCacheKey('supplier-orders:v4', this.orderQueryParams());
    },
    applyOrdersResponse(data) {
      applyPaginatedData(this, data, 'orders');
    },
    saveTableState() {
      saveTableStateSnapshot(this.tableStateKey, this);
    },
    restoreTableState() {
      const state = restoreTableStateSnapshot(this.tableStateKey, {
        page: 1,
        searchQuery: '',
        filters: { supplierQuery: '', customerQuery: '', status: '', prepaidBalance:false, receiptFrom:'', receiptTo:'' },
      });
      this.page = state.page;
      this.searchQuery = state.searchQuery;
      this.filters = {
        supplierQuery: state.filters?.supplierQuery || '',
        customerQuery: state.filters?.customerQuery || '',
        status: state.filters?.status || '',
        prepaidBalance: !!state.filters?.prepaidBalance,
        receiptFrom: state.filters?.receiptFrom || '',
        receiptTo: state.filters?.receiptTo || '',
      };
    },
    onFiltersChanged() {
      window.clearTimeout(this.searchTimer);
      this.searchTimer = window.setTimeout(() => {
        this.page = 1;
        this.saveTableState();
        this.fetchOrders();
      }, 300);
    },
    changePage(page) {
      changeTablePage(this, page, 'fetchOrders');
    },

    openModal()          { this.$router.push(`${this.sectionPath}/new`); },
    editOrder(order)     { this.saveTableState(); this.$router.push(`${this.sectionPath}/${order.id}`); },

    /* --- действия --- */
    async deleteOrder(id) {
      if (!await confirmDelete('Delete this order?')) return;
      try {
        await axios.delete(`/api/supplier-order/${id}/`);
        clearCacheByPrefix('supplier-orders:');
        this.orders = this.orders.filter(o => o.id !== id);
        this.totalCount = Math.max(0, this.totalCount - 1);
      } catch (e) { console.error(e); showNotice('Unable to delete order.'); }
    },
    showQr(url) {
      this.showQrContent = true;
      this.qrModalUrl = url;
    },
    closeQr() {
      this.showQrContent = false;
      this.qrModalUrl = null;
    }
  }
};
</script>

<style scoped>
.supplier-list-filters :deep(.form-control), .supplier-list-filters .form-select { min-height:31px; padding:.25rem .5rem; font-size:.875rem; }
.supplier-list-filters .form-select { padding-right:2rem; }
.receipt-filter-row { display:flex; flex-wrap:wrap; justify-content:center; align-items:center; gap:.75rem 1rem; }
.receipt-date-group { display:flex; align-items:center; flex-wrap:wrap; justify-content:center; gap:8px; max-width:100%; }
.receipt-date-group > label { font-size:.8125rem; }
.receipt-range { display:grid; width:390px; max-width:100%; grid-template-columns:repeat(2,minmax(0,1fr)) auto; gap:6px; }
.receipt-prepayment { display:inline-flex; align-items:center; gap:8px; margin:0; font-size:.8125rem; }
.receipt-range-error { flex-basis:100%; text-align:center; }
@media(max-width:575px) { .receipt-range { grid-template-columns:minmax(0,1fr) auto; } .receipt-range > .input-group:first-child { grid-column:1 / -1; } }
.modal-backdrop {
  display: none;
}

.modal-backdrop.show {
  display: block;
}

.sent-badge {
  display: inline-flex;
  align-items: center;
  padding: 0.18rem 0.52rem;
  border: 1px solid #badbcc;
  border-radius: 999px;
  background: #d1e7dd;
  color: #0f5132;
  font-size: 0.78rem;
  font-weight: 700;
  line-height: 1.1;
  vertical-align: middle;
}

.modal-fade-enter-active,
.modal-fade-leave-active {
  transition: opacity 0.3s ease, transform 0.3s ease;
}

.modal-fade-enter-from,
.modal-fade-leave-to {
  opacity: 0;
  transform: translateY(-10px);
}

.modal-fade-enter-to,
.modal-fade-leave-from {
  opacity: 1;
  transform: translateY(0);
}

.qr-modal {
  z-index: 1090;
}

.qr-backdrop {
  z-index: 1085;
}

.qr-dialog {
  width: min(440px, calc(100vw - 1rem));
  max-width: min(440px, calc(100vw - 1rem));
  margin-left: auto;
  margin-right: auto;
}

.qr-dialog .modal-body {
  padding: 1rem;
}

.qr-modal-frame {
  display: flex;
  align-items: center;
  justify-content: center;
  width: min(360px, calc(100vw - 4rem));
  height: min(360px, calc(100vw - 4rem));
  margin: 0 auto;
  padding: 14px;
  border: 1px solid #d8e0e7;
  border-radius: 8px;
  background: #fff;
}

.qr-modal-image {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
</style>

<style scoped>
.order-created-date {
  display: inline-block;
  margin-top: 2px;
  color: #6c757d;
}
.previous-year-date {
  padding: 1px 4px;
  border-radius: 3px;
  background-color: #eceff1;
}
</style>
