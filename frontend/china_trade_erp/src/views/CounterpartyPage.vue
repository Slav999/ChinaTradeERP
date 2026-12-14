<template>
  <div class="container mt-4">
    <ChatRecordPreview />
    <transition name="save-toast">
      <div v-if="saveToast" class="save-toast">
        {{ saveToast }}
      </div>
    </transition>

    <h1 class="mb-4">{{ $t('Counterparties') }}</h1>

    <!-- Search & Filters -->
    <div class="row mb-3 g-2">
      <div class="col-md-4">
        <input
            v-model.trim="searchQuery"
            @input="onSearchInput"
            type="text"
            class="form-control"
            :placeholder="$t('Search by name/code/email...')"
        />
      </div>
      <div class="col-md-2">
        <select v-model="filters.type" class="form-select" @change="onFiltersChanged">
          <option disabled selected hidden value="">{{ $t('Select region...') }}</option>
          <option value="china">{{ $t('Chinese') }}</option>
          <option value="local">{{ $t('Local') }}</option>
        </select>
      </div>
      <div class="col-md-2">
        <select v-model="filters.role" class="form-select" @change="onFiltersChanged">
          <option disabled selected hidden value="">{{ $t('Select role...') }}</option>
          <option value="supplier">{{ $t('Supplier') }}</option>
          <option value="customer">{{ $t('Customer') }}</option>
        </select>
      </div>
      <div class="col-md-2">
        <StatusSelect kind="counterparty"
            v-model="filters.status"
            :statuses="statuses"
            :placeholder="$t('Select status...')"
            clearable
            @change="onFiltersChanged"
        />
      </div>
      <div class="col-md-2 d-flex align-items-end">
        <button class="btn btn-secondary w-100" @click="resetFilters">{{ $t('Reset') }}</button>
      </div>
    </div>

    <!-- Add Button -->
    <div class="d-flex flex-wrap justify-content-center align-items-center gap-2 mb-3">
      <DirectoryExportButton kind="counterparties" :params="counterpartyQueryParams()" />
      <ImportPreviewButton @imported="fetchCounterparties()" v-if="canManageCounterparties" kind="counterparties" />
      <button v-if="canManageCounterparties" class="btn btn-primary" @click="openModal">{{ $t('+ Add Counterparty') }}</button>
      <span id="counterparties-columns" class="d-inline-flex"></span>
    </div>

    <!-- Table -->
    <TableLayout table-key="counterparties" :definitions="tableColumnDefinitions" toolbar-id="counterparties-columns">
      <template #default="{columns, desktop, columnsReady, shiftColumn, dragStart, drop, dragEnd}">
      <table class="table table-hover table-bordered align-middle counterparties-table">
        <thead class="table-light">
        <tr><template v-for="column in columns" :key="column.key">
<template v-if="column.key === 'name'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" class="counterparty-name-col"><div class="column-heading"><span class="column-heading-label">{{ $t('Name') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'region'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Region') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'roles'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Roles') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'phone'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" class="d-none d-md-table-cell"><div class="column-heading"><span class="column-heading-label">{{ $t('Phone') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'email'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" class="d-none d-md-table-cell"><div class="column-heading"><span class="column-heading-label">{{ $t('Email') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'source'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" class="d-none d-lg-table-cell"><div class="column-heading"><span class="column-heading-label">{{ $t('Source') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'code'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Code') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'address'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" class="d-none d-md-table-cell"><div class="column-heading"><span class="column-heading-label">{{ $t('Address') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'status'"><th :draggable="desktop" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd"><div class="column-heading"><span class="column-heading-label">{{ $t('Status') }}</span><ColumnMoveControls v-if="desktop" :columns="columns" :column-key="column.key" :disabled="!columnsReady" @move="shiftColumn(column.key, $event)" /></div></th></template>
<template v-if="column.key === 'actions'"><th data-column="actions" :draggable="false" @dragstart="dragStart($event, column.key)" @dragover.prevent @drop.prevent="drop(column.key)" @dragend="dragEnd" class="actions-col">{{ $t('Actions') }}</th></template>
</template></tr>
        </thead>
        <tbody>
        <tr
            v-for="item in counterparties"
            :class="{'last-opened-record': isLastOpened(item.id)}"
            :key="item.id"
            @click="canManageCounterparties && editCounterparty(item)"
            :style="canManageCounterparties ? 'cursor: pointer;' : ''"
        >
          <template v-for="column in columns" :key="column.key">
<template v-if="column.key === 'name'"><td>{{ item.name }}</td></template>
<template v-if="column.key === 'region'"><td>
              <span :class="['badge', item.type === 'china' ? 'bg-success' : 'bg-secondary']">
                {{ item.type === 'china' ? $t('Chinese') : $t('Local') }}
              </span>
          </td></template>
<template v-if="column.key === 'roles'"><td>
            <span v-if="item.is_supplier" class="badge bg-primary me-1">{{ $t('Supplier') }}</span>
            <span v-if="item.is_customer" class="badge bg-info text-dark">{{ $t('Customer') }}</span>
            <span v-if="!item.is_supplier && !item.is_customer" class="text-muted">—</span>
          </td></template>
<template v-if="column.key === 'phone'"><td class="d-none d-md-table-cell">{{ item.phone || '—' }}</td></template>
<template v-if="column.key === 'email'"><td class="d-none d-md-table-cell">{{ item.email || '—' }}</td></template>
<template v-if="column.key === 'source'"><td class="d-none d-lg-table-cell">{{ item.source || '—' }}</td></template>
<template v-if="column.key === 'code'"><td>{{ item.unique_code }}</td></template>
<template v-if="column.key === 'address'"><td class="d-none d-md-table-cell">{{ item.address || '—' }}</td></template>
<template v-if="column.key === 'status'"><td>
              <span
                  v-if="item.status && (item.status.display_name || item.status.name)"
                  class="badge rounded-pill"
                  :style="{ backgroundColor: item.status.color, color: '#fff' }"
              >
                {{ item.status.display_name || item.status.name }}
              </span>
            <span v-else class="text-muted">—</span>
          </td></template>
<template v-if="column.key === 'actions'"><td data-column="actions" class="actions-cell" @click.stop>
            <div class="actions-group">
              <ChatShareButton type="counterparty" :record-id="item.id" :title="item.name" compact />
              <button
                  v-if="item.qr_code_image"
                  class="btn btn-sm btn-secondary"
                  @click="showQr(item.qr_code_image)"
              >{{ $t('QR') }} </button>
              <button v-if="canManageCounterparties" class="btn btn-sm btn-danger" @click="deleteCounterparty(item.id)"> {{ $t('Delete') }} </button>
            </div>
          </td></template>
</template>
</tr>
        <tr v-if="isLoading">
          <td :colspan="columns.length" class="text-center text-muted">{{ $t('Loading...') }}</td>
        </tr>
        <tr v-else-if="!counterparties.length">
          <td :colspan="columns.length" class="text-center text-muted">{{ $t('No counterparties yet.') }} <HelpNextStep v-if="canManageCounterparties" topic="counterparties" /></td>
        </tr>
        </tbody>
      </table>

      </template>
      <template #mobile>
        <MobileRecordCard :class="{'last-opened-record': isLastOpened(item.id)}" v-for="item in counterparties" :key="item.id" :title="item.name" :subtitle="item.phone || item.email" :status="item.status" :openable="canManageCounterparties" @open="editCounterparty(item)">
          <span class="record-facts"><span v-if="item.is_supplier">{{ $t('Supplier') }}</span><span v-if="item.is_customer">{{ $t('Customer') }}</span><span>{{ $t('Code') }}: {{ item.unique_code || '—' }}</span></span>
          <template #actions><ChatShareButton type="counterparty" :record-id="item.id" :title="item.name" compact />
              <button
                  v-if="item.qr_code_image"
                  class="btn btn-sm btn-secondary"
                  @click="showQr(item.qr_code_image)"
              >{{ $t('QR') }} </button>
              <button v-if="canManageCounterparties" class="btn btn-sm btn-danger" @click="deleteCounterparty(item.id)"> {{ $t('Delete') }} </button></template>
        </MobileRecordCard>
        <div v-if="isLoading" class="text-center text-muted py-3" role="status">{{ $t('Loading...') }}</div>
        <div v-else-if="!counterparties.length" class="text-center text-muted py-3">{{ $t('No counterparties yet.') }} <HelpNextStep v-if="canManageCounterparties" topic="counterparties" /></div>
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

    <!-- Add/Edit Modal -->
    <div
        class="modal fade edit-modal"
        :class="{ show: showModal }"
        :style="showModal ? 'display: block;' : ''"
        tabindex="-1"
    >
      <div class="modal-dialog modal-dialog-centered modal-lg">
        <transition name="modal-fade">
          <div class="modal-content" v-if="showEditContent">
            <div class="modal-header">
              <h5 class="modal-title">{{ isEdit ? $t('Edit') : $t('Add') }} {{ $t('Counterparty') }}</h5>
              <button type="button" class="btn-close" @click="closeModal"></button>
            </div>
            <div class="modal-body">
              <!-- Audit Block -->
              <div
                  v-if="isEdit"
                  class="audit-info mt-3 mb-3 p-3 bg-light rounded border"
                  @click="openHistory"
                  style="cursor: pointer;"
              >
                <div class="row">
                  <div class="col text-muted small">
                    <strong>{{ $t('Created At:') }}</strong> {{ formatDate(counterpartyForm.created_at) }}
                  </div>
                  <div class="col text-muted small">
                    <strong>{{ $t('Updated At:') }}</strong> {{ formatDate(counterpartyForm.updated_at) }}
                  </div>
                </div>
                <div class="row mt-2">
                  <div class="col text-muted small">
                    <strong>{{ $t('Created By:') }}</strong> {{ $auditActor(counterpartyForm.created_by) }}
                  </div>
                  <div class="col text-muted small">
                    <strong>{{ $t('Updated By:') }}</strong> {{ $auditActor(counterpartyForm.updated_by) }}
                  </div>
                </div>
              </div>

              <form @submit.prevent="saveCounterparty">
                <div class="row gy-3">
                  <div class="col-md-6">
                    <label class="form-label">{{ $t('Name') }}<span class="required-marker" aria-hidden="true">*</span></label>
                    <input v-model="counterpartyForm.name" type="text" class="form-control" required/>
                  </div>
                  <div class="col-md-6">
                    <label class="form-label">{{ $t('Region') }} <HelpHint hint="supplier-region" /></label>
                    <select v-model="counterpartyForm.type" class="form-select">
                      <option value="china">{{ $t('Chinese') }}</option>
                      <option value="local">{{ $t('Local') }}</option>
                    </select>
                  </div>
                  <div class="col-12">
                    <label class="form-label">{{ $t('Roles') }}</label>
                    <div class="d-flex flex-wrap gap-3">
                      <div class="form-check">
                        <input
                            id="counterpartyIsSupplier"
                            v-model="counterpartyForm.is_supplier"
                            class="form-check-input"
                            type="checkbox"
                        />
                        <label class="form-check-label" for="counterpartyIsSupplier">{{ $t('Supplier') }}</label>
                      </div>
                      <div class="form-check">
                        <input
                            id="counterpartyIsCustomer"
                            v-model="counterpartyForm.is_customer"
                            class="form-check-input"
                            type="checkbox"
                        />
                        <label class="form-check-label" for="counterpartyIsCustomer">{{ $t('Customer') }}</label>
                      </div>
                    </div>
                  </div>
                  <div class="col-md-6">
                    <label class="form-label">{{ $t('Unique Code') }}</label>
                    <input v-model="counterpartyForm.unique_code" class="form-control"/>
                  </div>
                  <div class="col-md-6">
                    <label class="form-label">{{ $t('Status') }}</label>
                    <StatusSelect kind="counterparty" v-model="counterpartyForm.status_id" :statuses="statuses" />
                  </div>
                  <div class="col-md-6">
                    <label class="form-label">{{ $t('Phone') }}</label>
                    <input v-model="counterpartyForm.phone" class="form-control"/>
                  </div>
                  <div class="col-md-6">
                    <label class="form-label">{{ $t('Email') }}</label>
                    <input type="email" v-model="counterpartyForm.email" class="form-control"/>
                  </div>
                  <div class="col-12">
                    <label class="form-label">{{ $t('Address') }}</label>
                    <input v-model="counterpartyForm.address" class="form-control"/>
                  </div>
                  <div class="col-12">
                    <label class="form-label">{{ $t('Source') }}</label>
                    <input v-model="counterpartyForm.source" class="form-control"/>
                  </div>
                  <div class="col-12">
                    <label class="form-label">{{ $t('QR Code Image') }}</label>
                    <input ref="qrInput" type="file" class="form-control" @change="handleQrUpload"/>
                    <div
                        v-if="qrPreview"
                        class="qr-preview-box mt-2 mb-2"
                        :title="$t('Open QR')"
                        @click="showQr(qrPreview)"
                    >
                      <img :src="qrPreview" class="qr-preview-image" alt="QR preview"/>
                    </div>
                  </div>
                </div>
              </form>
              <CounterpartyResources ref="counterpartyResources" v-if="showModal" :key="selectedId || 'new'" :counterparty-id="selectedId ? Number(selectedId) : null" :is-supplier="counterpartyForm.is_supplier" :is-customer="counterpartyForm.is_customer" :can-manage="canManageCounterparties" @changed="refreshCounterpartyAudit" />
            </div>
            <div class="modal-footer">
              <div v-if="isEdit && selectedId" class="me-auto d-flex flex-wrap gap-2">
                <ChatShareButton type="counterparty" :record-id="Number(selectedId)" :title="counterpartyForm.name" @shared="closeModal" />
                <RelatedChatsButton v-if="showModal" type="counterparty" :record-id="Number(selectedId)" :title="counterpartyForm.name" @opened="closeModal" />
              </div>
              <button class="btn btn-secondary" @click="closeModal">{{ $t('Cancel') }}</button>
              <button v-if="canManageCounterparties" class="btn btn-primary" @click="saveCounterparty">
                {{ isEdit ? $t('Save') : 'Create' }}
              </button>
            </div>
          </div>
        </transition>
      </div>
    </div>
    <div class="modal-backdrop fade edit-backdrop" :class="{ show: showModal }"></div>

    <!-- History Modal -->
    <div
        class="modal fade history-modal"
        :class="{ show: showHistoryModal }"
        :style="showHistoryModal ? 'display: block;' : ''"
        tabindex="-1"
    >
      <div class="modal-dialog modal-dialog-centered modal-lg">
        <transition name="modal-fade">
          <div class="modal-content" v-if="showHistoryContent">
            <div class="modal-header">
              <h5 class="modal-title">{{ $t('Change History') }}</h5>
              <button type="button" class="btn-close" @click="closeHistory"></button>
            </div>
            <div class="modal-body history-modal-body">
              <table v-if="historyLogs.length" class="table table-striped">
                <thead>
                <tr>
                  <th>{{ $t('Date') }}</th>
                  <th>{{ $t('User') }}</th>
                  <th>{{ $t('Field') }}</th>
                  <th>{{ $t('From') }}</th>
                  <th>{{ $t('To') }}</th>
                </tr>
                </thead>
                <tbody>
                <tr v-for="(log, idx) in historyLogs" :key="idx" data-i18n-skip>
                  <td>{{ log.changed_at }}</td>
                  <td>{{ $auditActor(log.changed_by) }}</td>
                  <td>{{ fieldLabel(log.field_name) }}</td>
                  <td>{{ formatValue(log.field_name, log.old_value) }}</td>
                  <td>{{ formatValue(log.field_name, log.new_value) }}</td>
                </tr>
                </tbody>
              </table>
              <div v-else class="text-center text-muted py-4">
                {{ $t('No changes found.') }}
              </div>
            </div>
            <div class="modal-footer">
              <button class="btn btn-secondary" @click="closeHistory">{{ $t('Close') }}</button>
            </div>
          </div>
        </transition>
      </div>
    </div>
    <div class="modal-backdrop fade history-backdrop" :class="{ show: showHistoryModal }"></div>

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
              <button type="button" class="btn-close" @click="qrModalUrl = null"></button>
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
import {useLastOpenedRecord} from '../composables/useLastOpenedRecord';
import ColumnMoveControls from '../components/ColumnMoveControls.vue';
import MobileRecordCard from '../components/MobileRecordCard.vue';
import TableLayout from '../components/TableLayout.vue';
import { confirmDelete } from '../utils/confirmDelete';
import axios from '../axios';
import ChatRecordPreview from '../components/ChatRecordPreview.vue';
import ChatShareButton from '../components/ChatShareButton.vue';
import RelatedChatsButton from '../components/RelatedChatsButton.vue';
import debounce from 'lodash/debounce';
import { clearCacheByPrefix, getCachedJson, setCachedJson } from '../utils/pageCache';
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
import { accessState, hasPermission, PERMISSIONS } from '../access';
import StatusSelect from '../components/StatusSelect.vue';
import CounterpartyResources from '../components/CounterpartyResources.vue';

const TABLE_STATE_KEY = 'counterparties-table-state';

export default {
  setup() { return useLastOpenedRecord('counterparties'); },
  name: 'CounterpartyView',
  components: { ColumnMoveControls, MobileRecordCard, TableLayout, ChatShareButton, RelatedChatsButton, ChatRecordPreview, StatusSelect, CounterpartyResources },
  data() {
    return {
      showEditContent: true,
      showHistoryContent: true,
      showQrContent: true,
      counterparties: [],
      statuses: [],
      showModal: false,
      isEdit: false,
      selectedId: null,
      qrPreview: null,
      qrModalUrl: null,
      historyLogs: [],
      showHistoryModal: false,
      saveToast: '',
      saveToastTimer: null,
      searchQuery: '',
      filters: {type: '', role: '', status: ''},
      page: 1,
      pageSize: DEFAULT_PAGE_SIZE,
      totalCount: 0,
      isLoading: false,
      defaultForm: {
        id: null,
        name: '',
        type: 'local',
        is_supplier: false,
        is_customer: true,
        unique_code: '',
        address: '',
        phone: '',
        email: '',
        source: '',
        status_id: null,
        qr_code_image: null,
        created_at: null,
        created_by: null,
        updated_at: null,
        updated_by: null
      },
      counterpartyForm: {}
    };
  },
  created() {
    this.resetForm();
    this.restoreTableState();
    this.fetchCounterparties({ useCache: true });
    this.fetchStatuses();
  },
  computed: {
    tableColumnDefinitions() { return [
      {key:'name',label:'Name'},
      {key:'region',label:'Region'},
      {key:'roles',label:'Roles'},
      {key:'phone',label:'Phone'},
      {key:'email',label:'Email'},
      {key:'source',label:'Source'},
      {key:'code',label:'Code'},
      {key:'address',label:'Address'},
      {key:'status',label:'Status'},
      {key:'actions',label:'Actions'}
    ]; },
    canManageCounterparties() {
      return hasPermission(PERMISSIONS.COUNTERPARTIES_MANAGE, accessState.user);
    },
    totalPages() {
      return pageMeta(this.page, this.totalCount, this.pageSize).totalPages;
    },
    pageStart() {
      return pageMeta(this.page, this.totalCount, this.pageSize).pageStart;
    },
    pageEnd() {
      return pageMeta(this.page, this.totalCount, this.pageSize).pageEnd;
    }
  },
  methods: {
    async refreshCounterpartyAudit() {
      const id = this.selectedId;
      if (!id) return;
      try {
        const {data} = await axios.get(`/api/counterparties/${id}/`);
        if (id !== this.selectedId) return;
        for (const field of ['created_at', 'created_by', 'updated_at', 'updated_by']) this.counterpartyForm[field] = data[field];
        clearCacheByPrefix('counterparties:');
      } catch { /* Keep unsaved card fields on temporary network failure. */ }
    },
    onSearchInput: debounce(function () {
      this.onFiltersChanged();
    }, 300),
    onFiltersChanged() {
      this.page = 1;
      this.saveTableState();
      this.fetchCounterparties();
    },
    resetFilters() {
      this.searchQuery = '';
      this.filters = {type: '', role: '', status: ''};
      this.page = 1;
      this.saveTableState();
      this.fetchCounterparties();
    },
    resetForm() {
      this.counterpartyForm = {...this.defaultForm};
    },
    async fetchCounterparties({ useCache = false } = {}) {
      const cacheKey = this.counterpartiesCacheKey();
      const cached = getCachedTablePage(cacheKey, useCache);
      if (cached) {
        this.applyCounterpartiesResponse(cached);
      }

      this.isLoading = !cached;
      try {
        const res = await axios.get('/api/counterparties/', {
          params: this.counterpartyQueryParams()
        });
        setCachedTablePage(cacheKey, res.data);
        this.applyCounterpartiesResponse(res.data);
        this.isLoading = false;
      } catch (e) {
        console.error(e);
        this.isLoading = false;
      }
    },
    async fetchStatuses() {
      const cached = getCachedJson('counterparty-statuses');
      if (cached) {
        this.statuses = cached;
        return;
      }

      const res = await axios.get('/api/counterparty-statuses/');
      this.statuses = res.data;
      setCachedJson('counterparty-statuses', this.statuses);
    },
    counterpartyQueryParams() {
      return {
        page: this.page,
        page_size: this.pageSize,
        search: this.searchQuery || undefined,
        type: this.filters.type || undefined,
        role: this.filters.role || undefined,
        status: this.filters.status || undefined,
      };
    },
    counterpartiesCacheKey() {
      return makeTableCacheKey('counterparties', this.counterpartyQueryParams());
    },
    applyCounterpartiesResponse(data) {
      applyPaginatedData(this, data, 'counterparties');
    },
    saveTableState() {
      saveTableStateSnapshot(TABLE_STATE_KEY, this);
    },
    restoreTableState() {
      const state = restoreTableStateSnapshot(TABLE_STATE_KEY, {
        page: 1,
        searchQuery: '',
        filters: {type: '', role: '', status: ''},
      });
      this.page = state.page;
      this.searchQuery = state.searchQuery;
      this.filters = {
        type: state.filters?.type || '',
        role: state.filters?.role || '',
        status: state.filters?.status || '',
      };
    },
    changePage(page) {
      changeTablePage(this, page, 'fetchCounterparties');
    },
    openModal() {
      this.resetForm();
      this.isEdit = false;
      this.showModal = true;
      this.showEditContent = true;
      this.selectedId = null;
      this.qrPreview = null;
      this.resetQrInput();
    },
    closeModal() {
      if (this.$refs.counterpartyResources && !this.$refs.counterpartyResources.canClose()) return;
      this.showModal = false;
      this.resetQrInput();
    },
    editCounterparty(item) {
      this.markOpened(item.id);
      this.counterpartyForm = {
        ...this.defaultForm,
        ...item,
        status_id: item.status?.id || null,
        qr_code_image: null
      };
      this.isEdit = true;
      this.showModal = true;
      this.selectedId = item.id;
      this.qrPreview = item.qr_code_image || null;
      this.resetQrInput();
    },
    async saveCounterparty() {
      if (this.$refs.counterpartyResources && !await this.$refs.counterpartyResources.savePendingDeposit()) return;
      try {
        const formData = new FormData();
        Object.entries(this.counterpartyForm).forEach(([k, v]) => {
          if (v !== null && v !== undefined) formData.append(k, v);
        });
        const cfg = {headers: {'Content-Type': 'multipart/form-data'}};
        let res;
        if (this.isEdit && this.selectedId) {
          res = await axios.put(`/api/counterparties/${this.selectedId}/`, formData, cfg);
          const idx = this.counterparties.findIndex(x => x.id === this.selectedId);
          if (idx !== -1) this.counterparties.splice(idx, 1, res.data);
        } else {
          res = await axios.post('/api/counterparties/', formData, cfg);
          this.counterparties.unshift(res.data);
          this.isEdit = true;
          this.selectedId = res.data.id;
        }
        this.counterpartyForm = {
          ...this.defaultForm,
          ...res.data,
          status_id: res.data.status?.id || null,
          qr_code_image: null
        };
        this.qrPreview = res.data.qr_code_image || null;
        this.resetQrInput();
        clearCacheByPrefix('counterparties:');
        clearCacheByPrefix('counterparty-options');
        clearCacheByPrefix('supplier-orders:');
        clearCacheByPrefix('customer-orders:');
        this.fetchCounterparties();
        this.showSaveToast('Counterparty saved');
      } catch (err) {
        console.error('Save error:', err.response?.data || err);
      }
    },
    showSaveToast(message) {
      this.saveToast = message;
      clearTimeout(this.saveToastTimer);
      this.saveToastTimer = setTimeout(() => {
        this.saveToast = '';
      }, 1800);
    },
    async deleteCounterparty(id) {
      if (await confirmDelete('Delete this counterparty?')) {
        try {
          await axios.delete(`/api/counterparties/${id}/`);
          clearCacheByPrefix('counterparties:');
          clearCacheByPrefix('counterparty-options');
          this.counterparties = this.counterparties.filter(x => x.id !== id);
          this.totalCount = Math.max(0, this.totalCount - 1);
        } catch (error) {
          const detail = error.response?.data?.detail || 'Unable to delete counterparty.';
          showNotice(detail);
        }
      }
    },
    showQr(url) {
      this.showQrContent = true;
      this.qrModalUrl = url;
    },
    closeQr() {
      this.showQrContent = false;
      this.qrModalUrl = null;
    },
    handleQrUpload(ev) {
      const f = ev.target.files[0];
      if (f) {
        this.counterpartyForm.qr_code_image = f;
        this.qrPreview = URL.createObjectURL(f);
      }
    },
    resetQrInput() {
      this.counterpartyForm.qr_code_image = null;
      if (this.$refs.qrInput) {
        this.$refs.qrInput.value = '';
      }
    },
    openHistory() {
      if (!this.selectedId) return;
      this.showEditContent = false;    // прячем форму
      axios.get(`/api/counterparties/${this.selectedId}/history/`)
          .then(res => {
            this.historyLogs = res.data;
            this.showHistoryContent = true;
            this.showHistoryModal = true;  // открываем историю
          });
    },
    closeHistory() {
      this.showHistoryModal = false;
      this.showHistoryContent = false;
      if (this.isEdit) this.showEditContent = true;
    },
    fieldLabel(key) {
      const map = {
        name: 'Name',
        type: 'Region',
        is_supplier: 'Supplier role',
        is_customer: 'Customer role',
        address: 'Address',
        phone: 'Phone',
        email: 'Email',
        source: 'Source',
        status_id: 'Status',
        qr_code_image: 'QR Image',
        deposit_supplier: 'Supplier deposit', deposit_customer: 'Customer deposit',
        document_added: 'Document added', document_removed: 'Document removed'
      };
      return this.$t(map[key] || { is_archived: 'Archived', is_stock_item: 'Warehouse item', minimum_stock: 'Minimum stock', average_monthly_consumption: 'Average monthly consumption' }[key] || key);
    },
    formatValue(field, val) {
      if (field === 'status_id') {
        const s = this.statuses.find(x => String(x.id) === String(val));
        return this.$auditDirectory(s, 'counterpartyStatus');
      }
      if (field === 'qr_code_image') {
        return val ? val.split('/').pop() : '—';
      }
      return this.$auditBoolean(field, val);
    },
    formatDate(value) {
      return value
          ? new Date(value).toLocaleString()
          : '—';
    }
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

.history-modal-body {
  max-height: calc(100vh - 220px);
  overflow-y: auto;
}

.counterparties-table th,
.counterparties-table td {
  padding: 0.55rem 0.6rem;
}

.counterparties-table .badge {
  font-weight: 600;
}

.counterparty-name-col {
  min-width: 180px;
}

.actions-col {
  min-width: 145px;
}

.actions-cell {
  min-width: 145px;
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

.qr-preview-box,
.qr-modal-frame {
  display: flex;
  align-items: center;
  justify-content: center;
  margin-left: auto;
  margin-right: auto;
  border: 1px solid #d8e0e7;
  border-radius: 8px;
  background: #fff;
}

.qr-preview-box {
  width: 220px;
  height: 220px;
  padding: 12px;
  cursor: pointer;
  transition: border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
}

.qr-preview-box:hover {
  border-color: #7f95a8;
  box-shadow: 0 8px 22px rgba(47, 63, 80, 0.12);
  transform: translateY(-1px);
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

.qr-preview-image,
.qr-modal-image {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.qr-modal-frame {
  width: min(360px, calc(100vw - 4rem));
  height: min(360px, calc(100vw - 4rem));
  padding: 14px;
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
