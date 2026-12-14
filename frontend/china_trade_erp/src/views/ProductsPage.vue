<template>
  <div class="container mt-4">
    <transition name="save-toast">
      <div v-if="toastMessage" class="save-toast">
        {{ toastMessage }}
      </div>
    </transition>

    <h1 class="mb-4">{{ $t('Products') }}</h1>

    <!-- Search & Filters -->
    <div class="row mb-3 g-2">
      <div class="col-md-3">
        <input
            v-model.trim="searchQuery"
            @input="onSearchInput"
            type="text"
            class="form-control"
            :placeholder="$t('Search by name or SKU...')"
        />
      </div>
      <div class="col-md-2">
        <AutocompleteInput
            v-model.trim="filters.categoryQuery"
            @input="onSearchInput"
            :options="categories"
            :placeholder="$t('Filter by category...')"
            translate-options
        />
      </div>
      <div class="col-md-3">
        <AutocompleteInput
            v-model.trim="filters.supplierQuery"
            @input="onSearchInput"
            :options="suppliers"
            :placeholder="$t('Filter by supplier...')"
        />
      </div>
      <div class="col-md-2">
        <select v-model="filters.archiveStatus" class="form-select" @change="onFiltersChanged">
          <option value="active">{{ $t('Active') }}</option>
          <option value="archived">{{ $t('Archived') }}</option>
          <option value="all">{{ $t('All') }}</option>
        </select>
      </div>
      <div class="col-md-2 d-flex align-items-end">
        <button class="btn btn-secondary w-100" @click="resetFilters">{{ $t('Reset') }}</button>
      </div>
    </div>

    <!-- Add Button -->
    <div class="d-flex flex-wrap justify-content-center align-items-center gap-2 mb-3">
      <DirectoryExportButton kind="products" :params="productQueryParams()" />
      <ImportPreviewButton @imported="fetchProducts()" v-if="canManageProducts" kind="products" />
      <button v-if="canManageProducts" class="btn btn-primary" @click="openModal">{{ $t('+ Add Product') }}</button>
      <span id="products-columns" class="d-inline-flex"></span>
    </div>

    <!-- Table -->
    <TableLayout table-key="products" :definitions="tableColumnDefinitions" toolbar-id="products-columns">
      <template #default="{columns, desktop, columnsReady, shiftColumn, dragStart, drop, dragEnd}">
      <table class="table table-hover table-bordered align-middle">
        <thead class="table-light">
        <tr><template v-for="column in columns" :key="column.key">
<template v-if="column.key === 'name'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" class="product-name-col"><div class="column-heading"><span class="column-heading-label">{{ $t('Name') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'sku'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('SKU') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'category'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" class="d-none d-md-table-cell"><div class="column-heading"><span class="column-heading-label">{{ $t('Category') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'unit'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" class="d-none d-md-table-cell"><div class="column-heading"><span class="column-heading-label">{{ $t('Unit') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'supplier'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" class="d-none d-md-table-cell"><div class="column-heading"><span class="column-heading-label">{{ $t('Supplier') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'price'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" v-if="canViewAnyProductPrice"><div class="column-heading"><span class="column-heading-label">{{ productPriceHeader }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'actions'"><th data-column="actions" :draggable="false" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" class="actions-col">{{ $t('Actions') }}</th></template>
<th v-if="column.key === 'purchase_price'" :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Purchase price') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th>
<th v-if="column.key === 'sale_price'" :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Sale price') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th>
</template></tr>
        </thead>
        <tbody>
        <tr
            v-for="p in products"
            :key="p.id"
            @click="editProduct(p)"
            :class="{ 'archived-product-row': p.is_archived, 'last-opened-record': isLastOpened(p.id) }"
            style="cursor: pointer;"
        >
          <template v-for="column in columns" :key="column.key">
<template v-if="column.key === 'name'"><td>
            <div class="d-flex align-items-center gap-2">
              <span>{{ p.name }}</span>
              <span v-if="p.is_archived" class="badge rounded-pill text-bg-secondary">{{ $t('Archived') }}</span>
            </div>
            <div v-if="p.is_archived" class="small text-muted mt-1">
                {{ $t('Archived') }} {{ formatDate(p.archived_at) }}<span v-if="p.archived_by"> {{ $t('by') }} {{ p.archived_by }}</span>
            </div>
          </td></template>
<template v-if="column.key === 'sku'"><td>{{ p.sku }}</td></template>
<template v-if="column.key === 'category'"><td class="d-none d-md-table-cell">{{ p.category?.name ? $t(p.category.name) : '—' }}</td></template>
<template v-if="column.key === 'unit'"><td class="d-none d-md-table-cell">{{ p.unit?.name ? $t(p.unit.name) : '—' }}</td></template>
<template v-if="column.key === 'supplier'"><td class="d-none d-md-table-cell">{{ p.supplier?.name || '—' }}</td></template>
<template v-if="column.key === 'price'"><td v-if="canViewAnyProductPrice">
            <span v-if="canViewPurchasePrice">{{ formatMoney(p.purchase_price, '¥') }}</span>
            <span v-if="canViewPurchasePrice && canViewSalePrice"> / </span>
            <span v-if="canViewSalePrice">{{ formatMoney(p.sale_price, companyCurrencySymbol) }}</span>
          </td></template>
<template v-if="column.key === 'actions'"><td data-column="actions" class="actions-cell" @click.stop>
            <div class="actions-group">
              <ChatShareButton type="product" :record-id="p.id" :title="p.name" compact />
              <button
                  v-if="p.image"
                  class="btn btn-sm btn-secondary"
                  @click.stop="showImage(p.image)"
              >Фото
              </button>
              <button
                  v-if="p.is_archived && canManageProducts"
                  class="btn btn-sm btn-outline-primary"
                  @click.stop="restoreProduct(p.id)"
              >{{ $t('Restore') }} </button>
              <button
                  v-if="p.is_archived && isCompanyAdmin"
                  class="btn btn-sm btn-outline-danger"
                  @click.stop="permanentlyDeleteProduct(p.id)"
              >{{ $t('Delete permanently') }} </button>
              <button
                  v-if="!p.is_archived && canManageProducts"
                  class="btn btn-sm btn-outline-secondary"
                  @click.stop="archiveProduct(p.id)"
              >{{ $t('Archive') }} </button>
              <button
                  v-if="!p.is_archived && !p.has_history && canManageProducts"
                  class="btn btn-sm btn-danger"
                  @click.stop="deleteProduct(p.id)"
              >{{ $t('Delete') }} </button>
            </div>
          </td></template>
<td v-if="column.key === 'purchase_price'">{{ formatMoney(p.purchase_price, '¥') || '—' }}</td>
<td v-if="column.key === 'sale_price'">{{ formatMoney(p.sale_price, companyCurrencySymbol) || '—' }}</td>
</template>
</tr>
        <tr v-if="isLoading">
          <td :colspan="columns.length" class="text-center text-muted">{{ $t('Loading...') }}</td>
        </tr>
        <tr v-else-if="!products.length">
          <td :colspan="columns.length" class="text-center text-muted">{{ $t('No products found.') }} <HelpNextStep v-if="canManageProducts" topic="products" /></td>
        </tr>
        </tbody>
      </table>

      </template>
      <template #mobile>
        <MobileRecordCard :class="{'last-opened-record': isLastOpened(p.id)}" v-for="p in products" :key="p.id" :title="p.name" :subtitle="p.supplier?.name" :muted="p.is_archived" @open="editProduct(p)">
          <template #status><span v-if="p.is_archived" class="badge rounded-pill text-bg-secondary">{{ $t('Archived') }}</span></template>
          <template v-if="canViewAnyProductPrice" #amount><span v-if="canViewPurchasePrice" class="d-block">{{ formatMoney(p.purchase_price, '¥') }}</span><span v-if="canViewSalePrice" class="d-block">{{ formatMoney(p.sale_price, companyCurrencySymbol) }}</span></template>
          <span class="record-facts"><span>{{ $t('SKU') }}: {{ p.sku || '—' }}</span><span v-if="p.category?.name">{{ $t(p.category.name) }}</span></span>
          <template #actions><ChatShareButton type="product" :record-id="p.id" :title="p.name" compact />
              <button
                  v-if="p.image"
                  class="btn btn-sm btn-secondary"
                  @click.stop="showImage(p.image)"
              >Фото
              </button>
              <button
                  v-if="p.is_archived && canManageProducts"
                  class="btn btn-sm btn-outline-primary"
                  @click.stop="restoreProduct(p.id)"
              >{{ $t('Restore') }} </button>
              <button
                  v-if="p.is_archived && isCompanyAdmin"
                  class="btn btn-sm btn-outline-danger"
                  @click.stop="permanentlyDeleteProduct(p.id)"
              >{{ $t('Delete permanently') }} </button>
              <button
                  v-if="!p.is_archived && canManageProducts"
                  class="btn btn-sm btn-outline-secondary"
                  @click.stop="archiveProduct(p.id)"
              >{{ $t('Archive') }} </button>
              <button
                  v-if="!p.is_archived && !p.has_history && canManageProducts"
                  class="btn btn-sm btn-danger"
                  @click.stop="deleteProduct(p.id)"
              >{{ $t('Delete') }} </button></template>
        </MobileRecordCard>
        <div v-if="isLoading" class="text-center text-muted py-3" role="status">{{ $t('Loading...') }}</div>
        <div v-else-if="!products.length" class="text-center text-muted py-3">{{ $t('No products found.') }} <HelpNextStep v-if="canManageProducts" topic="products" /></div>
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

    <ProductAddEditModal
        :visible="showModal"
        :initial-product="isEdit ? productForm : null"
        :categories="categories"
        :units="units"
        :suppliers="suppliers"
        purchase-currency-symbol="¥"
        :sale-currency-symbol="companyCurrencySymbol"
        :read-only="productForm.is_archived || !canManageProducts"
        :can-view-purchase-price="canViewPurchasePrice"
        :can-edit-purchase-price="canEditPurchasePrice"
        :can-view-cost-price="canViewCostPrice"
        :can-view-cost-breakdown="canViewCostBreakdown"
        :can-view-sale-price="canViewSalePrice"
        :can-edit-sale-price="canEditCatalogSalePrice"
        @saved="onProductSaved"
        @reference-created="onReferenceCreated"
        @open-history="openHistory"
        @close="closeModal"
    />
    <ProductHistoryModal
        :visible="showHistoryModal"
        :product-id="productForm.id"
        :categories="categories"
        :units="units"
        :suppliers="suppliers"
        @close="closeHistory"
    />

    <!-- Image Preview Modal -->
    <div
        class="modal fade"
        :class="{ show: imageModalUrl }"
        :style="imageModalUrl ? 'display: block;' : ''"
        tabindex="-1"
    >
      <div class="modal-dialog modal-dialog-centered modal-lg">
        <transition name="modal-fade">
          <div class="modal-content" v-if="imageModalUrl">
            <div class="modal-header">
              <h6 class="modal-title">{{ $t('Image Preview') }}</h6>
              <button
                  type="button"
                  class="btn-close"
                  @click="closeImage"
              ></button>
            </div>
            <div class="modal-body text-center">
              <img
                  :src="imageModalUrl"
                  class="img-fluid"
                  alt="Product Image"
              />
            </div>
          </div>
        </transition>
      </div>
    </div>
    <div
        class="modal-backdrop fade"
        :class="{ show: imageModalUrl }"
    ></div>
  </div>
</template>

<script>
import { askAction, showNotice } from '../utils/confirmDelete';
import {useLastOpenedRecord} from '../composables/useLastOpenedRecord';
import ColumnMoveControls from '../components/ColumnMoveControls.vue';
import MobileRecordCard from '../components/MobileRecordCard.vue';
import TableLayout from '../components/TableLayout.vue';
import { confirmDelete } from '../utils/confirmDelete';
import axios from '../axios';
import ChatShareButton from '../components/ChatShareButton.vue';
import debounce from 'lodash/debounce';
import AutocompleteInput from '../components/AutocompleteInput.vue';
import ProductAddEditModal from '../components/ProductAddEditModal.vue';
import ProductHistoryModal from '../components/ProductHistoryModal.vue';
import { clearCacheByPrefix, getCachedJson, setCachedJson } from '../utils/pageCache';
import { accessState, hasPermission, PERMISSIONS, setCurrentUser } from '../access';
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

const TABLE_STATE_KEY = 'products-table-state';

export default {
  setup() { return useLastOpenedRecord('products'); },
  name: 'ProductView',
  components: { ColumnMoveControls, MobileRecordCard, TableLayout, ChatShareButton, AutocompleteInput, ProductAddEditModal, ProductHistoryModal },
  data() {
    return {
      products: [],
      currentUser: null,
      categories: [],
      units: [],
      suppliers: [],
      searchQuery: '',
      filters: {categoryQuery: '', supplierQuery: '', archiveStatus: 'active'},
      page: 1,
      pageSize: DEFAULT_PAGE_SIZE,
      totalCount: 0,
      isLoading: false,
      showModal: false,
      isEdit: false,
      showHistoryModal: false,
      imageModalUrl: null,
      toastMessage: '',
      toastTimer: null,
      productForm: {
        id: null,
        name: '',
        sku: '',
        category_id: null,
        unit_id: null,
        supplier_id: null,
        purchase_price: 0,
        sale_price: 0,
        cost_price: 0,
        automatic_sale_price: 0,
        sale_price_mode: 'automatic',
        applied_markup_pct: null,
        applied_markup_source: 'company',
        units_per_package: 1,
        weight_kg: 0,
        length_m: 0,
        width_m: 0,
        height_m: 0,
        image: null,
        created_at: null,
        created_by: null,
        updated_at: null,
        updated_by: null,
        is_archived: false,
        archived_at: null,
        archived_by: null,
        has_history: false,
        is_stock_item: false,
        minimum_stock_level: '',
        average_monthly_consumption: '',
        consumption_calculation_mode: 'automatic',
        purchase_batch_size: '',
      },
      systemSettings: null,
    };
  },
  created() {
    this.restoreTableState();
    this.fetchAll();
  },
  watch: {
    '$route.query.chatRecord': {
      immediate: true,
      async handler(value) {
        if (!value || !/^\d+$/.test(String(value))) return;
        try {
          const { data } = await axios.get(`/api/products/${value}/`);
          if (String(this.$route.query.chatRecord) === String(value)) this.editProduct(data);
        } catch { showNotice('Товар недоступен или у вас нет прав на просмотр.'); }
      },
    },
  },
  computed: {
    tableColumnDefinitions() { return [
      {key:'name',label:'Name'},
      {key:'sku',label:'SKU'},
      {key:'category',label:'Category'},
      {key:'unit',label:'Unit'},
      {key:'supplier',label:'Supplier'},
      {key:'price',label:this.productPriceHeader,available:this.canViewAnyProductPrice},
      {key:'actions',label:'Actions'},
      {key:'purchase_price',label:'Purchase price',defaultVisible:false,available:this.canViewPurchasePrice},
      {key:'sale_price',label:'Sale price',defaultVisible:false,available:this.canViewSalePrice}
    ]; },
    totalPages() {
      return pageMeta(this.page, this.totalCount, this.pageSize).totalPages;
    },
    pageStart() {
      return pageMeta(this.page, this.totalCount, this.pageSize).pageStart;
    },
    pageEnd() {
      return pageMeta(this.page, this.totalCount, this.pageSize).pageEnd;
    },
    companyCurrencySymbol() {
      return this.systemSettings?.company_currency_symbol || this.systemSettings?.company_currency_code || '';
    },
    isCompanyAdmin() {
      return Boolean(this.currentUser?.is_company_admin);
    },
    canManageProducts() {
      return hasPermission(PERMISSIONS.PRODUCTS_MANAGE, accessState.user);
    },
    canViewPurchasePrice() {
      return hasPermission(PERMISSIONS.PURCHASE_PRICE_VIEW, accessState.user);
    },
    canEditPurchasePrice() {
      return hasPermission(PERMISSIONS.PURCHASE_PRICE_MANAGE, accessState.user);
    },
    canViewCostPrice() {
      return hasPermission(PERMISSIONS.COST_PRICE_VIEW, accessState.user);
    },
    canViewCostBreakdown() {
      return hasPermission(PERMISSIONS.COMPANY_SETTINGS_MANAGE, accessState.user);
    },
    canViewSalePrice() {
      return hasPermission(PERMISSIONS.SALE_PRICE_VIEW, accessState.user);
    },
    canEditCatalogSalePrice() {
      return hasPermission(PERMISSIONS.CATALOG_SALE_PRICE_MANAGE, accessState.user);
    },
    canViewAnyProductPrice() {
      return this.canViewPurchasePrice || this.canViewSalePrice;
    },
    productPriceHeader() {
      if (this.canViewPurchasePrice && this.canViewSalePrice) return this.$t('Purchase / Sale Price');
      return this.canViewPurchasePrice ? this.$t('Purchase Price') : this.$t('Sale Price');
    },
    productTableColumnCount() {
      return this.canViewAnyProductPrice ? 7 : 6;
    },
  },
  methods: {
    onSearchInput: debounce(function () {
      this.page = 1;
      this.saveTableState();
      this.fetchProducts();
    }, 300),
    onFiltersChanged() {
      this.page = 1;
      this.saveTableState();
      this.fetchProducts();
    },
    async fetchAll() {
      await Promise.all([
        this.fetchProducts({ useCache: true }),
        this.fetchCategories(),
        this.fetchUnits(),
        this.fetchSuppliers(),
        this.fetchSettings(),
        this.fetchCurrentUser(),
      ]);
    },
    async fetchCurrentUser() {
      const { data } = await axios.get('/api/auth/me/');
      this.currentUser = data;
      setCurrentUser(data);
    },
    async fetchSettings() {
      const res = await axios.get('/api/settings/');
      this.systemSettings = res.data[0] || null;
    },
    async fetchProducts({ useCache = false } = {}) {
      const cacheKey = this.productsCacheKey();
      const cached = getCachedTablePage(cacheKey, useCache);
      if (cached) {
        this.applyProductsResponse(cached);
      }

      this.isLoading = !cached;
      try {
        const res = await axios.get('/api/products/', {
          params: this.productQueryParams()
        });
        setCachedTablePage(cacheKey, res.data);
        this.applyProductsResponse(res.data);
      } catch (e) {
        console.error(e);
        showNotice('Unable to load products');
      } finally {
        this.isLoading = false;
      }
    },
    async fetchCategories() {
      const cached = getCachedJson('product-categories');
      if (cached) {
        this.categories = cached;
        return;
      }

      const res = await axios.get('/api/product-category/');
      this.categories = res.data;
      setCachedJson('product-categories', this.categories);
    },
    async fetchUnits() {
      const cached = getCachedJson('product-units');
      if (cached) {
        this.units = cached;
        return;
      }

      const res = await axios.get('/api/units/');
      this.units = res.data;
      setCachedJson('product-units', this.units);
    },
    async fetchSuppliers() {
      const cached = getCachedJson('counterparty-options:supplier');
      if (cached) {
        this.suppliers = cached;
        return;
      }

      const res = await axios.get('/api/counterparties/options/', { params: { role: 'supplier' } });
      this.suppliers = res.data;
      setCachedJson('counterparty-options:supplier', this.suppliers);
    },
    resetFilters() {
      this.searchQuery = '';
      this.filters = {categoryQuery: '', supplierQuery: '', archiveStatus: 'active'};
      this.page = 1;
      this.saveTableState();
      this.fetchProducts();
    },
    productQueryParams() {
      return {
        page: this.page,
        page_size: this.pageSize,
        search: this.searchQuery || undefined,
        category_query: this.filters.categoryQuery || undefined,
        supplier_query: this.filters.supplierQuery || undefined,
        archive_status: this.filters.archiveStatus || 'active',
      };
    },
    productsCacheKey() {
      return makeTableCacheKey('products', this.productQueryParams());
    },
    applyProductsResponse(data) {
      applyPaginatedData(this, data, 'products');
    },
    saveTableState() {
      saveTableStateSnapshot(TABLE_STATE_KEY, this);
    },
    restoreTableState() {
      const state = restoreTableStateSnapshot(TABLE_STATE_KEY, {
        page: 1,
        searchQuery: '',
        filters: {categoryQuery: '', supplierQuery: '', archiveStatus: 'active'},
      });
      this.page = state.page;
      this.searchQuery = state.searchQuery;
      this.filters = {
        categoryQuery: state.filters?.categoryQuery || '',
        supplierQuery: state.filters?.supplierQuery || '',
        archiveStatus: state.filters?.archiveStatus || 'active',
      };
    },
    changePage(page) {
      changeTablePage(this, page, 'fetchProducts');
    },
    openModal() {
      this.productForm = {
        id: null,
        name: '',
        sku: '',
        category_id: null,
        unit_id: null,
        supplier_id: null,
        purchase_price: 0,
        sale_price: 0,
        cost_price: 0,
        automatic_sale_price: 0,
        sale_price_mode: 'automatic',
        applied_markup_pct: null,
        applied_markup_source: 'company',
        units_per_package: 1,
        weight_kg: 0,
        length_m: 0,
        width_m: 0,
        height_m: 0,
        image: null,
        created_at: null,
        created_by: null,
        updated_at: null,
        updated_by: null,
        is_archived: false,
        archived_at: null,
        archived_by: null,
        has_history: false,
      };
      this.isEdit = false;
      this.showModal = true;
    },
    closeModal() {
      this.showModal = false;
      if (this.$route.query.chatRecord) {
        const query = { ...this.$route.query };
        delete query.chatRecord;
        this.$router.replace({ path: this.$route.path, query });
      }
    },
    onProductSaved(product) {
      const idx = this.products.findIndex(x => x.id === product.id);
      if (idx !== -1) {
        this.products.splice(idx, 1, product);
      } else {
        this.products.unshift(product);
        this.totalCount += 1;
      }
      this.productForm = this.productToForm(product);
      this.isEdit = true;
      clearCacheByPrefix('products:');
      this.fetchProducts();
    },
    onReferenceCreated({type, item}) {
      if (type === 'category') {
        this.categories.push(item);
        setCachedJson('product-categories', this.categories);
      } else if (type === 'unit') {
        this.units.push(item);
        setCachedJson('product-units', this.units);
      } else if (type === 'supplier') {
        this.suppliers.push(item);
        setCachedJson('counterparty-options:supplier', this.suppliers);
      }
    },
    editProduct(item) {
      this.markOpened(item.id);
      this.productForm = this.productToForm(item);
      this.isEdit = true;
      this.showModal = true;
    },
    productToForm(item) {
      return {
        id: item.id,
        name: item.name,
        sku: item.sku,
        category_id: item.category?.id || null,
        unit_id: item.unit?.id || null,
        supplier_id: item.supplier?.id || null,
        purchase_price: item.purchase_price,
        sale_price: item.sale_price,
        cost_price: item.cost_price,
        automatic_sale_price: item.automatic_sale_price,
        sale_price_mode: item.sale_price_mode || 'automatic',
        applied_markup_pct: item.applied_markup_pct,
        applied_markup_source: item.applied_markup_source || 'company',
        units_per_package: item.units_per_package ?? 1,
        weight_kg: item.weight_kg ?? 0,
        length_m: item.length_m ?? 0,
        width_m: item.width_m ?? 0,
        height_m: item.height_m ?? 0,
        image: null,
        created_at: item.created_at,
        created_by: item.created_by,
        updated_at: item.updated_at,
        updated_by: item.updated_by,
        is_archived: item.is_archived || false,
        archived_at: item.archived_at || null,
        archived_by: item.archived_by || null,
        has_history: item.has_history || false,
        is_stock_item: Boolean(item.is_stock_item),
        minimum_stock_level: item.minimum_stock_level ?? '',
        average_monthly_consumption: item.average_monthly_consumption ?? '',
        consumption_calculation_mode: item.consumption_calculation_mode || 'automatic',
        purchase_batch_size: item.purchase_batch_size ?? '',
      };
    },
    showToast(message) {
      this.toastMessage = message;
      clearTimeout(this.toastTimer);
      this.toastTimer = setTimeout(() => {
        this.toastMessage = '';
      }, 1800);
    },
    formatMoney(value, symbol = '') {
      const numberValue = Number(String(value ?? 0).replace(',', '.'));
      const amount = Number.isFinite(numberValue) ? numberValue.toFixed(2) : value;
      return symbol ? `${symbol} ${amount}` : amount;
    },
    formatApiError(error) {
      const data = error.response?.data;
      if (!data) return 'Unable to save product';
      if (typeof data === 'string') return data;

      const labels = {
        name: 'Name',
        sku: 'SKU',
        supplier_id: 'Supplier',
        category_id: 'Category',
        unit_id: 'Unit',
      };

      return Object.entries(data)
          .map(([field, messages]) => {
            const label = labels[field] || field;
            const text = Array.isArray(messages) ? messages.join(' ') : messages;
            return `${label}: ${text}`;
          })
          .join('\n');
    },
    async deleteProduct(id) {
      if (await confirmDelete('Delete this product permanently?')) {
        try {
          await axios.delete(`/api/products/${id}/`);
          clearCacheByPrefix('products:');
          this.products = this.products.filter(x => x.id !== id);
          this.totalCount = Math.max(0, this.totalCount - 1);
          this.showToast('Product deleted');
        } catch (error) {
          showNotice(this.formatApiError(error));
        }
      }
    },
    async archiveProduct(id) {
      if (await askAction('Move this product to archive?')) {
        try {
          const { data } = await axios.post(`/api/products/${id}/archive/`);
          clearCacheByPrefix('products:');
          if (this.filters.archiveStatus === 'active') {
            this.products = this.products.filter(x => x.id !== id);
            this.totalCount = Math.max(0, this.totalCount - 1);
          } else {
            const idx = this.products.findIndex(x => x.id === id);
            if (idx !== -1) this.products.splice(idx, 1, data);
          }
          this.showToast('Product archived');
        } catch (error) {
          showNotice(this.formatApiError(error));
        }
      }
    },
    async restoreProduct(id) {
      try {
        const { data } = await axios.post(`/api/products/${id}/restore/`);
        clearCacheByPrefix('products:');
        if (this.filters.archiveStatus === 'archived') {
          this.products = this.products.filter(x => x.id !== id);
          this.totalCount = Math.max(0, this.totalCount - 1);
        } else {
          const idx = this.products.findIndex(x => x.id === id);
          if (idx !== -1) this.products.splice(idx, 1, data);
        }
        this.showToast('Product restored');
      } catch (error) {
        showNotice(this.formatApiError(error));
      }
    },
    async permanentlyDeleteProduct(id) {
      if (await confirmDelete('Permanently delete this product? This action cannot be undone.')) {
        try {
          await axios.delete(`/api/products/${id}/permanent-delete/`);
          clearCacheByPrefix('products:');
          this.products = this.products.filter(x => x.id !== id);
          this.totalCount = Math.max(0, this.totalCount - 1);
          this.showToast('Product deleted');
        } catch (error) {
          showNotice(this.formatApiError(error));
        }
      }
    },
    openHistory() {
      if (!this.isEdit) return;
      this.showHistoryModal = true;
    },
    closeHistory() {
      this.showHistoryModal = false;
    },
    showImage(url) {
      this.imageModalUrl = url;
    },
    closeImage() {
      this.imageModalUrl = null;
    },
    formatDate(val) {
      return val ? new Date(val).toLocaleString() : '—';
    },
  }
};
</script>

<style scoped>
.modal-backdrop {
  display: none;
}

.modal-backdrop.show {
  display: block;
}

.modal-fade-enter-active, .modal-fade-leave-active {
  transition: opacity 0.3s ease, transform 0.3s ease;
}

.modal-fade-enter-from, .modal-fade-leave-to {
  opacity: 0;
  transform: translateY(-10px);
}

.modal-fade-enter-to, .modal-fade-leave-from {
  opacity: 1;
  transform: translateY(0);
}

.history-modal-body {
  max-height: calc(100vh - 220px);
  overflow-y: auto;
}

.table td, .table th {
  vertical-align: middle;
}

.product-name-col {
  min-width: 170px;
}

.actions-col {
  min-width: 250px;
}

.actions-cell {
  min-width: 250px;
}

.actions-group {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
  align-items: center;
}

.actions-group .btn {
  white-space: nowrap;
}

.archived-product-row {
  color: #6c757d;
}

.table > tbody > tr.archived-product-row > * {
  background-color: #f8f9fa;
}

.save-toast {
  position: fixed;
  top: 82px;
  left: 50%;
  z-index: 1080;
  min-width: 180px;
  padding: 0.65rem 0.9rem;
  border: 1px solid #badbcc;
  border-radius: 0.375rem;
  background: #d1e7dd;
  color: #0f5132;
  box-shadow: 0 8px 22px rgba(15, 81, 50, 0.16);
  font-weight: 600;
  text-align: center;
  transform: translateX(-50%);
}

.save-toast-enter-active,
.save-toast-leave-active {
  transition: opacity 0.25s ease, transform 0.25s ease;
}

.save-toast-enter-from,
.save-toast-leave-to {
  opacity: 0;
  transform: translate(-50%, -8px);
}
</style>
