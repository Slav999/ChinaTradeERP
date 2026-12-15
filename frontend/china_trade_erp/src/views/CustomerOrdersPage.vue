<template>
  <div class="container mt-4">
    <h1 class="mb-4">{{ $t('Customer Orders') }}</h1>

    <!-- Search & Filters -->
    <div class="row mb-3 g-2">
      <div class="col-md-4">
        <input
            v-model.trim="searchQuery"
            @input="onFiltersChanged"
            type="text"
            class="form-control"
            :placeholder="$t('Search by order#, customer, track...')"
        />
      </div>
      <div class="col-md-3">
        <AutocompleteInput
            v-model.trim="filters.customerQuery"
            @input="onFiltersChanged"
            :options="customers"
            :placeholder="$t('Customer...')"
        />
      </div>
      <div class="col-md-3">
        <select v-model="filters.status" class="form-select" @change="onFiltersChanged">
          <option disabled value="">{{ $t('Select status...') }}</option>
          <option v-for="s in statuses" :key="s.id" :value="s.id">{{ s.name }}</option>
        </select>
      </div>
      <div class="col-md-2 d-flex align-items-end">
        <button class="btn btn-secondary w-100" @click="resetFilters">{{ $t('Reset') }}</button>
      </div>
    </div>

    <div v-if="receiptDateFilter" class="alert alert-info py-2 d-flex align-items-center gap-2 small">
      <span>{{ $t('Supplier receipt date') }}: {{ formatDate(receiptDateFilter) }}</span>
      <button type="button" class="btn-close ms-auto" :aria-label="$t('Clear date filter')" @click="clearReceiptFilter"></button>
    </div>

    <!-- Add Button -->
    <div class="d-flex flex-wrap justify-content-center align-items-center gap-2 mb-3">
      <button v-if="canManageOrders" class="btn btn-primary" @click="openModal"> {{ $t('+ Add Order') }} </button>
      <button
          class="btn btn-outline-secondary d-inline-flex align-items-center"
          @click="exportOrders"
      >
        <i class="bi bi-download me-1"></i> {{ $t('Export orders') }} </button>
      <ImportPreviewButton @imported="fetchOrders()" v-if="canManageOrders" kind="customer" />
      <button v-if="canViewFinancialReports" class="btn btn-outline-primary" :disabled="isLoading" @click="showAnalytics = true">{{ $t('Customer analytics') }}</button>
      <span id="customer_orders-columns" class="d-inline-flex align-items-start"></span>
    </div>
    <OrderAnalyticsModal v-if="showAnalytics" kind="customer" :options="customers" :initial-query="filters.customerQuery" @close="showAnalytics = false" />

    <!-- Table -->
    <TableLayout table-key="customer_orders" :definitions="tableColumnDefinitions" toolbar-id="customer_orders-columns">
      <template #default="{columns, desktop, columnsReady, shiftColumn, dragStart, drop, dragEnd}">
      <table class="table table-hover table-bordered align-middle">
        <thead class="table-light">
        <tr><template v-for="column in columns" :key="column.key">
<template v-if="column.key === 'number'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Order#') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'customer'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Customer') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'shipment'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Shipment') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'status'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Status') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'actions'"><th data-column="actions" :draggable="false" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd">{{ $t('Actions') }}</th></template>
<th v-if="column.key === 'planned_receipt'" :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Plan Receipt') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th>
<th v-if="column.key === 'production_due'" :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Production deadline') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th>
<th v-if="column.key === 'sent'" :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Sent at') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th>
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
<template v-if="column.key === 'customer'"><td>{{ item.customer?.name || '—' }}</td></template>
<template v-if="column.key === 'shipment'"><td>{{ formatDate(item.shipment_date) }}</td></template>
<template v-if="column.key === 'status'"><td>
              <span
                  v-if="item.status"
                  class="badge rounded-pill"
                  :style="{ backgroundColor: item.status.color, color: '#fff' }"
              >{{ item.status.display_name || item.status.name }}</span>
            <span v-else class="text-muted">—</span>
          </td></template>
<template v-if="column.key === 'actions'"><td data-column="actions" @click.stop>
            <ChatShareButton type="customer_order" :record-id="item.id" :title="`Заказ покупателя №${item.order_number}`" class="me-1" compact />
            <button v-if="canManageOrders" class="btn btn-sm btn-danger" @click="deleteOrder(item.id)"> {{ $t('Delete') }} </button>
          </td></template>
<td v-if="column.key === 'planned_receipt'">{{ formatDate(item.planned_receipt_date) || '—' }}</td>
<td v-if="column.key === 'production_due'">{{ formatDate(item.production_due_date) || '—' }}</td>
<td v-if="column.key === 'sent'">{{ formatDate(item.sent_at) || '—' }}</td>
</template>
</tr>
        <tr v-if="isLoading">
          <td :colspan="columns.length" class="text-center text-muted">{{ $t('Loading...') }}</td>
        </tr>
        <tr v-else-if="!orders.length">
          <td :colspan="columns.length" class="text-center text-muted">{{ $t('No orders yet.') }} <HelpNextStep v-if="canManageOrders" topic="customer" /></td>
        </tr>
        </tbody>
      </table>

      </template>
      <template #mobile>
        <MobileRecordCard :class="{'last-opened-record': isLastOpened(item.id)}" v-for="item in orders" :key="item.id" :title="`${$t('Order')} №${item.order_number}`" :date="formatDate(item.created_at)" :subtitle="item.customer?.name" :status="item.status" :amount="canViewSalePrice ? formatCardMoney(item.total_after_discount, item.currency_code || companyCurrencyCode) : ''" @open="editOrder(item)">
          <template #actions><ChatShareButton type="customer_order" :record-id="item.id" :title="`Заказ покупателя №${item.order_number}`" class="me-1" compact />
            <button v-if="canManageOrders" class="btn btn-sm btn-danger" @click="deleteOrder(item.id)"> {{ $t('Delete') }} </button></template>
        </MobileRecordCard>
        <div v-if="isLoading" class="text-center text-muted py-3" role="status">{{ $t('Loading...') }}</div>
        <div v-else-if="!orders.length" class="text-center text-muted py-3">{{ $t('No orders yet.') }} <HelpNextStep v-if="canManageOrders" topic="customer" /></div>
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
  </div>
</template>

<script>
import { showNotice } from '../utils/confirmDelete';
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

const TABLE_STATE_KEY = 'customer-orders-table-state';
const STATUS_CACHE_KEY = 'customer-order-statuses:v2';

export default {
  setup() { return useLastOpenedRecord('customer-orders'); },
  name: 'CustomerOrdersPage',
  components: { ColumnMoveControls, MobileRecordCard, TableLayout, ChatShareButton, AutocompleteInput, OrderAnalyticsModal },
  data() {
    return {
      /* справочники */
      customers: [],
      statuses: [],

      /* список заказов */
      orders: [],

      /* фильтрация */
      searchQuery: '',
      filters: {customerQuery: '', status: ''},
      page: 1,
      pageSize: DEFAULT_PAGE_SIZE,
      totalCount: 0,
      isLoading: false,
      searchTimer: null,
      showAnalytics: false,
    };
  },

  computed: {
    receiptDateFilter() { const date=this.$route.query.supplier_receipt_date; return typeof date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(date) ? date : ''; },
    canViewSalePrice() { return hasPermission(PERMISSIONS.SALE_PRICE_VIEW, accessState.user); },
    companyCurrencyCode() { return accessState.user?.company_currency_code || 'RUB'; },
    tableColumnDefinitions() { return [
      {key:'number',label:'Order#'},
      {key:'customer',label:'Customer'},
      {key:'shipment',label:'Shipment'},
      {key:'status',label:'Status'},
      {key:'actions',label:'Actions'},
      {key:'planned_receipt',label:'Plan Receipt',defaultVisible:false},
      {key:'production_due',label:'Production deadline',defaultVisible:false},
      {key:'sent',label:'Sent at',defaultVisible:false}
    ]; },
    canManageOrders() {
      return hasPermission(PERMISSIONS.CUSTOMER_ORDERS_MANAGE, accessState.user);
    },
    canViewFinancialReports() {
      return hasPermission(PERMISSIONS.FINANCIAL_REPORTS_VIEW, accessState.user);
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
    receiptDateFilter() { this.prepareReceiptFilter(); this.fetchOrders(); },
  },
  mounted() { window.addEventListener('order-receipt-filter', this.handleReceiptNotification); },
  beforeUnmount() { window.removeEventListener('order-receipt-filter', this.handleReceiptNotification); window.clearTimeout(this.searchTimer); },
  created() {
    this.restoreTableState();
    if (this.receiptDateFilter) this.prepareReceiptFilter();
    this.fetchAux();
    this.fetchOrders({ useCache: true });
  },

  methods: {
    formatCardMoney,
    async exportOrders() {
      try {
        const res = await axios.get('/api/customer-order/export/', {
          params: { ...this.orderQueryParams(), page: undefined, page_size: undefined },
          responseType: 'blob'
        });
        // создаём ссылку и кликаем для скачивания
        const url = window.URL.createObjectURL(new Blob([res.data]));
        const a = document.createElement('a');
        a.href = url;
        a.download = 'customer_orders.xlsx';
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
        const cachedCustomers = getCachedJson('counterparty-options:customer');
        const cachedStatuses = getCachedJson(STATUS_CACHE_KEY);

        if (cachedCustomers) this.customers = cachedCustomers;
        if (cachedStatuses) this.statuses = cachedStatuses;

        const requests = [];
        if (!cachedCustomers) requests.push(axios.get('/api/counterparties/options/', { params: { role: 'customer' } }));
        if (!cachedStatuses) requests.push(axios.get('/api/customer-order-statuses/'));

        const responses = await Promise.all(requests);
        let idx = 0;
        if (!cachedCustomers) {
          this.customers = responses[idx].data;
          setCachedJson('counterparty-options:customer', this.customers);
          idx += 1;
        }
        if (!cachedStatuses) {
          this.statuses = responses[idx].data;
          setCachedJson(STATUS_CACHE_KEY, this.statuses);
        }
      } catch (e) {
        console.error(e);
        showNotice('Unable to load reference data.');
      }
    },
    async fetchOrders({ useCache = false } = {}) {
      const cacheKey = this.ordersCacheKey();
      const cached = getCachedTablePage(cacheKey, useCache);
      if (cached) {
        this.applyOrdersResponse(cached);
      }

      this.isLoading = !cached;
      try {
        const res = await axios.get('/api/customer-order/', {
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
    formatDate(v) {
      return v ? new Date(v).toLocaleDateString() : '—';
    },
    formatDateTime(v) {
      return v ? new Date(v).toLocaleString() : '—';
    },
    resetFilters() {
      if (this.receiptDateFilter) { this.clearReceiptFilter(); return; }
      this.searchQuery = '';
      this.filters = {customerQuery: '', status: ''};
      this.page = 1;
      this.saveTableState();
      this.fetchOrders();
    },

    /* --- переходы --- */
    handleReceiptNotification(event) {
      if (event.detail?.path === this.$route.path && event.detail?.query?.supplier_receipt_date === this.receiptDateFilter) {
        this.prepareReceiptFilter(); this.fetchOrders();
      }
    },
    prepareReceiptFilter() {
      window.clearTimeout(this.searchTimer); this.page=1; this.searchQuery='';
      this.filters={customerQuery:'', status:''};
    },
    clearReceiptFilter() { const query={...this.$route.query}; delete query.supplier_receipt_date; this.$router.replace({query}); },
    orderQueryParams() {
      return {
        page: this.page,
        page_size: this.pageSize,
        supplier_receipt_date: this.receiptDateFilter || undefined,
        search: this.searchQuery || undefined,
        customer_query: this.filters.customerQuery || undefined,
        status: this.filters.status || undefined,
      };
    },
    ordersCacheKey() {
      return makeTableCacheKey('customer-orders:v2', this.orderQueryParams());
    },
    applyOrdersResponse(data) {
      applyPaginatedData(this, data, 'orders');
    },
    saveTableState() {
      saveTableStateSnapshot(TABLE_STATE_KEY, this);
    },
    restoreTableState() {
      const state = restoreTableStateSnapshot(TABLE_STATE_KEY, {
        page: 1,
        searchQuery: '',
        filters: {customerQuery: '', status: ''},
      });
      this.page = state.page;
      this.searchQuery = state.searchQuery;
      this.filters = {
        customerQuery: state.filters?.customerQuery || '',
        status: state.filters?.status || '',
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

    openModal() {
      this.$router.push('/customer-orders/new');
    },
    editOrder(order) {
      this.$router.push(`/customer-orders/${order.id}`);
    },

    /* --- действия --- */
    async deleteOrder(id) {
      if (!await confirmDelete('Delete this order?')) return;
      try {
        await axios.delete(`/api/customer-order/${id}/`);
        clearCacheByPrefix('customer-orders:');
        this.orders = this.orders.filter(o => o.id !== id);
        this.totalCount = Math.max(0, this.totalCount - 1);
      } catch (e) {
        console.error(e);
        showNotice('Unable to delete order.');
      }
    }
  }
};
</script>

<style scoped>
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
