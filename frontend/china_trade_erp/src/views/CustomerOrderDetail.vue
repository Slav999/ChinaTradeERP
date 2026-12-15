<template>
  <div class="container mt-4 order-detail-page">
    <!-- Заголовок + «Назад» -->
    <div class="d-flex flex-wrap justify-content-between align-items-start gap-3 mb-3">
      <div class="order-heading">
      <h1 class="order-detail-title"><button type="button" class="btn btn-sm btn-outline-secondary me-2" :title="$t('Back to Orders')" :aria-label="$t('Back to Orders')" @click="goBack"><i class="bi bi-arrow-left" aria-hidden="true"></i></button>{{ $t('Customer order') }} <span v-if="isEdit" class="text-nowrap" :title="$t('Automatically assigned order number')">№{{ orderForm.order_number }}</span><small v-else class="text-muted">{{ $t('New Order') }}</small></h1>
        <OrderResponsible v-model="orderForm.responsible_id" :person="orderForm.responsible" kind="customer" :new-order="!isEdit" :disabled="!canManageOrders" @selected="orderForm.responsible = $event" />
      </div>
      <div class="order-actions">
        <ChatShareButton v-if="selectedId" type="customer_order" :record-id="Number(selectedId)" :title="`Заказ покупателя №${orderForm.order_number || selectedId}`" />
        <RelatedChatsButton v-if="selectedId" type="customer_order" :record-id="Number(selectedId)" :title="`Заказ покупателя №${orderForm.order_number || selectedId}`" />
        <div v-if="canManageOrders" class="send-action">
        <button
          class="btn btn-primary"
          :disabled="isSending || !isEdit || !orderItems.length || hasUnsavedChanges"
            :title="$t(!orderItems.length ? 'Add at least one position before sending the order.' : (hasUnsavedChanges ? 'Save changes before sending the order.' : ''))"
          @click="sendToCustomer"
        >
          {{ $t(isSending ? 'Sending...' : 'Send to Customer') }}
        </button>
          <div v-if="orderForm.sent_at" class="sent-note">
            {{ $t('Sent') }} {{ formatDate(orderForm.sent_at) }}
          </div>
        </div>
        <button
          v-if="isEdit && canManageSupplierOrders"
          class="btn btn-outline-primary"
          :disabled="isCreatingSupplierOrders"
          @click="createSupplierOrders"
        >
          {{ supplierOrdersActionLabel }}
        </button>
        <HelpHint v-if="isEdit && canManageSupplierOrders" hint="create-purchases" />
        <button v-if="canManageOrders" type="button" class="btn btn-success" :disabled="isSaving" @click="saveOrder">
          {{ isSaving ? $t('Saving...') : (isEdit ? $t('Update Order') : $t('Create Order')) }}
        </button>
      </div>
    </div>
    <div v-if="selectedId && canViewSalePrice" class="order-payment-row mb-3">
      <CustomerOrderPayments :order-id="Number(selectedId)" :revision="`${orderForm.updated_at || ''}:${paymentRevision}`" :can-manage="canManageOrders" :disabled="isSaving || isSending" :dirty="hasUnsavedChanges" :cancelled="orderForm.status?.code === 'cancelled'" :before-record="saveBeforePayment" @changed="refreshPaymentFiles" />
    </div>
    <transition name="save-toast">
      <div v-if="saveToast" class="save-toast">
        {{ saveToast }}
      </div>
    </transition>


    <!-- Табы -->
    <ul class="nav nav-tabs mb-3">
      <li class="nav-item">
        <button
          class="nav-link"
          :class="{ active: activeTab==='order' }"
          @click="activeTab = 'order'"
        >{{ $t('Order') }}</button>
      </li>
      <li class="nav-item">
        <button
          class="nav-link"
          :class="{ active: activeTab==='positions' }"
          @click="activeTab = 'positions'"
        >{{ $t('Positions') }} <span class="badge bg-secondary ms-1">{{ orderItems.length }}</span></button>
      </li>
      <li class="nav-item">
        <button
          class="nav-link"
          :class="{ active: activeTab==='docs' }"
          @click="activeTab = 'docs'"
        >{{ $t('Related documents') }} <span class="badge bg-secondary ms-1">{{ relatedDocs.length }}</span></button>
      </li>
      <li class="nav-item">
        <button
          class="nav-link"
          :class="{ active: activeTab==='files' }"
          @click="activeTab = 'files'"
        >{{ $t('Files') }} <span class="badge bg-secondary ms-1">{{ filesCount }}</span></button>
      </li>
    </ul>

    <!-- Форма заказа -->
    <transition name="fade">
      <div v-if="activeTab==='order'">
        <!-- AUDIT-BLOCK -->
        <button v-if="isEdit" type="button" class="order-audit-line" @click="openHistory">
          <span>{{ $t('Updated By:') }} {{ $auditActor(orderForm.updated_by) }} · {{ formatDate(orderForm.updated_at) }}</span>
          <span class="text-primary"><i class="bi bi-clock-history me-1"></i>{{ $t('Change History') }}</span>
        </button>

        <form @submit.prevent="saveOrder">
          <fieldset :disabled="!canManageOrders" class="p-0 m-0 border-0">
          <div class="order-form-sections">
<section class="order-field-section"><h2>{{ $t('Order details') }}</h2><div class="row g-2">
<div class="col-12 col-md-6 col-xl-4">
              <label class="form-label small">{{ $t('Customer') }}</label>
              <div class="input-group input-group-sm">
                <SearchableCounterpartySelect
                  v-model="orderForm.customer_id"
                  :options="customers"
                  :placeholder="$t('Select customer...')"
                  size="sm"
                />
                <IconButton
                  icon="plus-lg"
                  variant="outline-secondary"
                  size="sm"
                  :title="$t('Create customer')"
                  @click="openCounterpartyModal('customer')"
                />
              </div>
            </div>
<div class="col-12 col-md-6 col-xl-4">
              <label class="form-label small">{{ $t('Status') }}</label>
              <StatusSelect kind="customer" v-model="orderForm.status_id" :statuses="statuses" size="sm" />
            </div>
</div></section>
<section class="order-field-section"><h2>{{ $t('Production and delivery') }} <HelpHint v-if="hasSupplierOrders" hint="linked-order-dates" /></h2><div class="row g-2">
<div class="col-12 col-md-6 col-xl-4">
              <label class="form-label small">{{ $t('Production Due') }}</label>
              <input :value="orderForm.production_due_date" type="date" readonly class="form-control form-control-sm"
                  :title="$t('Updated from linked supplier orders.')" />
            </div>
<div class="col-12 col-md-6 col-xl-4">
              <label class="form-label small">{{ $t('Plan Receipt') }}</label>
              <input v-model="orderForm.planned_receipt_date" type="date" class="form-control form-control-sm"
                  :readonly="orderForm.planned_receipt_date_from_suppliers"
                  :title="orderForm.planned_receipt_date_from_suppliers ? $t('Updated from linked supplier orders.') : ''" />
            </div>
<div class="col-12 col-md-6 col-xl-4">
              <label class="form-label small">{{ $t('Shipment') }}</label>
              <input v-model="orderForm.shipment_date" type="date" class="form-control form-control-sm" />
            </div>
<div class="col-12 col-md-6">
              <label class="form-label small">{{ $t('Shipping Address') }}</label>
              <textarea v-model="orderForm.shipping_address" class="form-control form-control-sm" rows="2"></textarea>
            </div>
</div></section>
<section class="order-field-section order-comments"><h2>{{ $t('Comments') }}</h2><div class="row g-2">
<div class="col-12 col-md-6">
              <label class="form-label small">{{ $t('Comment to customer') }}</label>
              <textarea v-model="orderForm.customer_comment" :placeholder="$t('This comment is included in the PDF sent to the customer.')" class="form-control form-control-sm" rows="2"></textarea>
            </div>
<div class="col-12 col-md-6">
              <label class="form-label small">{{ $t('Order comment') }}</label>
              <textarea v-model="orderForm.internal_comment" class="form-control form-control-sm" rows="2"></textarea>
            </div>
</div></section>
</div>
          </fieldset>
        </form>
      </div>
    </transition>

    <!-- Related Documents Tab -->
    <transition name="fade">
      <div v-if="activeTab==='docs'">
        <RelatedDocumentsTree
          :root="relatedRoot"
          :children="relatedDocs"
          empty-text="No supplier orders linked yet."
        />
      </div>
    </transition>

    <!-- Files Tab -->
    <transition name="fade">
      <div v-if="activeTab==='files'">
        <div class="compact-files-block">
          <label class="form-label small">{{ $t('Attachments') }}</label>
          <input
            v-if="canManageOrders"
            type="file"
            multiple
            class="form-control form-control-sm mb-2"
            @change="e => attachments = Array.from(e.target.files)"
          />
          <ul class="attachment-list">
            <li v-for="att in existingAttachments" :key="att.id" class="d-flex align-items-center mb-1">
              <div class="flex-grow-1 min-width-0">
                <button v-if="att.category && att.category !== 'attachment'" type="button" class="btn btn-link p-0 text-start text-break" @click="downloadPaymentFile(att)">{{ attachmentName(att) }}</button>
                <a v-else :href="att.file" target="_blank" class="text-break">{{ attachmentName(att) }}</a>
                <div v-if="att.category && att.category !== 'attachment'" class="small text-muted">
                  {{ $t(att.category === 'payment' ? 'Payment document' : att.delivery_status === 'sent' ? 'Sent commercial offer' : 'Commercial offer: delivery unconfirmed') }} · {{ formatDate(att.uploaded_at) }} · {{ formatMoney(att.document_amount) }} {{ att.currency_code }}
                </div>
              </div>
              <IconButton
                v-if="canManageOrders && (!att.category || att.category === 'attachment' || canViewSalePrice)"
                icon="trash"
                variant="outline-danger"
                size="sm"
                class="ms-2"
                :title="$t('Delete attachment')"
                @click="deleteAttachment(att.id)"
              />
            </li>
          </ul>
        </div>
      </div>
    </transition>

    <!-- Positions Tab -->
    <transition name="fade">
      <div v-if="activeTab==='positions'">
        <div v-if="canManageOrders" class="position-search position-relative compact-position-search mb-3">
          <input
            v-model="positionSearch"
            @input="fetchProductSuggestions"
            type="text"
            class="form-control form-control-sm"
            :placeholder="$t('Find product by name or SKU...')"
          />
          <ul
            v-if="positionSearch.length >= 1"
            class="list-group position-absolute w-100 product-suggestions-list"
          >
            <li
              v-for="p in productSuggestions"
              :key="p.id"
              class="list-group-item list-group-item-action product-suggestion p-1"
              @click="addPosition(p)"
            >
              {{ p.name }} ({{ p.sku }}) — {{ p.unit?.name || '—' }}
            </li>
            <li
              v-if="!productSuggestions.length"
              class="list-group-item list-group-item-action product-suggestion text-primary p-1"
              @click="openProductModalWithName"
            >
              + Create new product: “{{ positionSearch }}”
            </li>
          </ul>
        </div>
        <div v-if="hasOrderDiscount" class="alert alert-light border small py-2 mb-2 compact-position-notice"> {{ $t('Remove the order discount before setting discounts on product lines.') }} </div>

        <div class="positions-layout">
          <div class="positions-table-wrap">
            <table class="table table-sm align-middle positions-table">
              <thead v-if="orderItems.length">
                <tr>
                  <th class="product-col">{{ $t('Product') }}</th>
                  <th class="qty-col">{{ $t('Qty') }}</th>
                  <th class="unit-col">{{ $t('Unit') }}</th>
                  <th v-if="canViewSalePrice" class="money-col text-end">{{ $t('Sale price') }}</th>
                  <th v-if="canViewSalePrice" class="discount-col">{{ $t('Discount, %') }}</th>
                  <th v-if="canViewSalePrice" class="money-col text-end">{{ $t('Total') }}</th>
                  <th v-if="canManageOrders" class="action-col"></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in orderItems" :key="item.id">
                  <td class="product-col product-link" @click="openProductModalForEdit(item.product)">
                    {{ item.product.name }}
                  </td>
                  <td class="qty-col">
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      class="form-control form-control-sm qty-input"
                      :disabled="!canManageOrders"
                      v-model.number="item.quantity"
                      @change="updatePosition(item)"
                    />
                  </td>
                  <td class="unit-col">{{ item.product.unit?.name || '—' }}</td>
                  <td v-if="canViewSalePrice" class="money-col">
                    <div class="input-group input-group-sm">
                      <input
                        v-model.number="item.unit_sale_price"
                        type="number" inputmode="decimal"
                        min="0"
                        step="0.01"
                        class="money-input form-control text-end"
                        :disabled="!canEditOrderSalePrice"
                        @change="updatePosition(item)"
                      />
                      <IconButton
                        v-if="canEditOrderSalePrice"
                        icon="arrow-counterclockwise"
                        variant="outline-secondary"
                        :title="$t('Restore product sale price')"
                        @click="resetSalePrice(item)"
                      />
                    </div>
                  </td>
                  <td v-if="canViewSalePrice" class="discount-col">
                    <input
                      type="text"
                      inputmode="numeric"
                      :disabled="hasOrderDiscount || !canEditOrderSalePrice"
                      class="form-control form-control-sm discount-input"
                      v-model="item.discount_percent"
                      @change="updatePosition(item)"
                    />
                  </td>
                  <td v-if="canViewSalePrice" class="money-col text-end fw-semibold">{{ formatMoney(itemTotalAfterDiscount(item)) }}</td>
                  <td v-if="canManageOrders" class="action-col">
                    <IconButton icon="trash" variant="outline-danger" size="sm" :title="$t('Remove position')" @click="removeItem(item.id)" />
                  </td>
                </tr>
                <tr v-if="!orderItems.length">
                  <td :colspan="customerPositionColumnCount" class="text-center text-muted">{{ $t('No positions yet.') }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="orderItems.length && canViewSalePrice" class="order-totals">
            <div class="d-flex justify-content-between align-items-center gap-3 mb-2">
              <span class="text-muted">{{ $t('Subtotal') }}</span>
              <strong>{{ formatMoney(positionsSubtotal) }}</strong>
            </div>
            <div class="d-flex justify-content-between align-items-center gap-3 mb-2">
              <label class="form-label small text-muted mb-0" for="order-discount">{{ $t('Order discount, %') }} <HelpHint hint="order-discount" /></label>
              <input
                id="order-discount"
                v-model="orderForm.discount_pct"
                type="text"
                inputmode="numeric"
                :disabled="hasLineDiscounts || !canEditOrderSalePrice"
                class="form-control form-control-sm discount-input"
              />
            </div>
            <div v-if="hasLineDiscounts" class="small text-muted mb-2"> {{ $t('Remove discounts from product lines before setting an order discount.') }} </div>
            <div class="d-flex justify-content-between align-items-center gap-3 mb-2">
              <span class="text-muted">{{ $t('Discount amount') }}</span>
              <span>{{ formatMoney(orderDiscountAmount) }}</span>
            </div>
            <div class="d-flex justify-content-between align-items-center gap-3 total-row">
              <span>{{ $t('Total') }}</span>
              <strong>{{ formatMoney(orderTotalAfterDiscount) }}</strong>
            </div>
          </div>
        </div>
      </div>
    </transition>

    <!-- HISTORY-MODAL -->
    <div
      class="modal fade"
      tabindex="-1"
      :class="{ show: showHistoryModal }"
      :style="showHistoryModal ? 'display: block;' : ''"
    >
      <div class="modal-dialog modal-dialog-centered modal-lg">
        <transition name="modal-fade">
          <div class="modal-content" v-if="showHistoryModal">
            <div class="modal-header">
              <h5 class="modal-title">{{ $t('Change History') }}</h5>
              <button type="button" class="btn-close" @click="closeHistory"></button>
            </div>
            <div class="modal-body history-modal-body">
              <p class="small text-muted">{{ $t('Created By:') }} {{ $auditActor(orderForm.created_by) }} · {{ formatDate(orderForm.created_at) }}</p>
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
                    <td>{{ formatHistoryValue(log.field_name, log.old_value) }}</td>
                    <td>{{ formatHistoryValue(log.field_name, log.new_value) }}</td>
                  </tr>
                </tbody>
              </table>
              <div v-else class="text-center text-muted py-4">{{ $t('No changes found.') }}</div>
            </div>
            <div class="modal-footer">
              <button class="btn btn-secondary" @click="closeHistory">{{ $t('Close') }}</button>
            </div>
          </div>
        </transition>
      </div>
    </div>
    <div class="modal-backdrop fade history-backdrop" :class="{ show: showHistoryModal }"></div>

    <ProductAddEditModal
      :visible="showProductModal"
      :initial-product="editingProduct"
      :categories="categories"
      :units="units"
      :suppliers="suppliers"
      :read-only="!canManageProducts"
      :can-view-purchase-price="canViewPurchasePrice"
      :can-edit-purchase-price="canEditPurchasePrice"
      :can-view-cost-price="canViewCostPrice"
      :can-view-cost-breakdown="canViewCostBreakdown"
      :can-view-sale-price="canViewSalePrice"
      :can-edit-sale-price="canEditCatalogSalePrice"
      @saved="onProductSaved"
      @reference-created="onReferenceCreated"
      @open-history="openProductHistory"
      @close="showProductModal = false"
    />

    <CounterpartyQuickAddModal
      :visible="showCounterpartyModal"
      :role="counterpartyModalRole"
      :title="counterpartyModalTitle"
      @saved="onCounterpartySaved"
      @close="showCounterpartyModal = false"
    />

    <!-- PRODUCT HISTORY-MODAL -->
    <div
      class="modal fade"
      tabindex="-1"
      :class="{ show: showProductHistoryModal }"
      :style="showProductHistoryModal ? 'display: block;' : ''"
    >
      <div class="modal-dialog modal-dialog-centered modal-lg">
        <transition name="modal-fade">
          <div class="modal-content" v-if="showProductHistoryModal">
            <div class="modal-header">
              <h5 class="modal-title">{{ $t('Product Change History') }}</h5>
              <button type="button" class="btn-close" @click="closeProductHistory"></button>
            </div>
            <div class="modal-body history-modal-body">
              <table v-if="productHistoryLogs.length" class="table table-striped">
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
                  <tr v-for="(log, idx) in productHistoryLogs" :key="idx" data-i18n-skip>
                    <td>{{ log.changed_at }}</td>
                    <td>{{ $auditActor(log.changed_by) }}</td>
                    <td>{{ productFieldLabel(log.field_name) }}</td>
                    <td>{{ formatProductHistoryValue(log.field_name, log.old_value) }}</td>
                    <td>{{ formatProductHistoryValue(log.field_name, log.new_value) }}</td>
                  </tr>
                </tbody>
              </table>
              <div v-else class="text-center text-muted py-4">{{ $t('No changes found.') }}</div>
            </div>
            <div class="modal-footer">
              <button class="btn btn-secondary" @click="closeProductHistory">{{ $t('Close') }}</button>
            </div>
          </div>
        </transition>
      </div>
    </div>
    <div class="modal-backdrop fade history-backdrop" :class="{ show: showProductHistoryModal }"></div>
  </div>
</template>

<script>
import { askAction, chooseExit, showNotice } from '../utils/confirmDelete';
import CustomerOrderPayments from '../components/CustomerOrderPayments.vue';
import OrderResponsible from '../components/OrderResponsible.vue';
import { confirmDelete } from '../utils/confirmDelete';
import axios from '../axios';
import '../styles/orderDetail.css';
import ChatShareButton from '../components/ChatShareButton.vue';
import RelatedChatsButton from '../components/RelatedChatsButton.vue';
import CounterpartyQuickAddModal from '../components/CounterpartyQuickAddModal.vue';
import ProductAddEditModal from '../components/ProductAddEditModal.vue';
import RelatedDocumentsTree from '../components/RelatedDocumentsTree.vue';
import SearchableCounterpartySelect from '../components/SearchableCounterpartySelect.vue';
import StatusSelect from '../components/StatusSelect.vue';
import IconButton from '../components/IconButton.vue';
import { clearCacheByPrefix } from '../utils/pageCache';
import { accessState, hasPermission, PERMISSIONS } from '../access';

export default {
  name: 'CustomerOrderDetail',
  components: { CustomerOrderPayments, OrderResponsible, RelatedChatsButton, ChatShareButton, CounterpartyQuickAddModal, ProductAddEditModal, RelatedDocumentsTree, SearchableCounterpartySelect, StatusSelect, IconButton },
  data() {
    return {
      isSending: false,
      paymentRevision: 0,
      isSaving: false,
      suppressLeaveGuard: false,
      saveToast: '',
      saveToastTimer: null,
      isCreatingSupplierOrders: false,
      activeTab: 'order',
      showHistoryModal: false,
      orderForm: {},
      defaultForm: {
        responsible_id: '', responsible: null,
        order_number: '',
        status_id: '',
        customer_id: '',
        planned_receipt_date: '',
        shipment_date: '',
        shipping_address: '',
        customer_comment: '',
        internal_comment: '',
        sent_at: null,
        discount_pct: 0,
      },
      existingAttachments: [],
      attachments: [],
      orderItems: [],
      positionSearch: '',
      productSuggestions: [],
      relatedRoot: null,
      relatedDocs: [],

      /* справочники */
      customers: [],
      suppliers: [],
      statuses: [],
      categories: [],
      units: [],

      /* history */
      historyLogs: [],
      productHistoryLogs: [],
      showProductHistoryModal: false,

      /* product modal */
      showProductModal: false,
      editingProduct: null,
      addProductToOrderAfterSave: false,
      showCounterpartyModal: false,
      counterpartyModalRole: 'customer',

      selectedId: null,
      savedSnapshot: '',
      savedItemIds: [],
    };
  },

  computed: {
    canManageOrders() {
      return hasPermission(PERMISSIONS.CUSTOMER_ORDERS_MANAGE, accessState.user);
    },
    canManageSupplierOrders() {
      return hasPermission(PERMISSIONS.SUPPLIER_ORDERS_MANAGE, accessState.user);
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
    canEditOrderSalePrice() {
      return this.canManageOrders && hasPermission(PERMISSIONS.ORDER_SALE_PRICE_MANAGE, accessState.user);
    },
    canEditCatalogSalePrice() {
      return hasPermission(PERMISSIONS.CATALOG_SALE_PRICE_MANAGE, accessState.user);
    },
    customerPositionColumnCount() {
      return 3 + (this.canViewSalePrice ? 3 : 0) + (this.canManageOrders ? 1 : 0);
    },
    isEdit() {
      return !!this.selectedId;
    },
    filesCount() {
      return this.existingAttachments.length + this.attachments.length;
    },
    hasSupplierOrders() {
      return this.relatedDocs.length > 0;
    },
    supplierOrdersActionLabel() {
      if (this.isCreatingSupplierOrders) {
        return this.hasSupplierOrders ? 'Updating...' : 'Creating...';
      }
      return this.hasSupplierOrders ? 'Update supplier orders' : 'Create supplier orders';
    },
    hasLineDiscounts() {
      return this.orderItems.some(item => this.numberOrZero(item.discount_percent) > 0);
    },
    positionsSubtotal() {
      return this.orderItems.reduce((sum, item) => sum + this.itemTotalAfterDiscount(item), 0);
    },
    orderDiscountAmount() {
      return this.positionsSubtotal * (this.numberOrZero(this.orderForm.discount_pct) / 100);
    },
    orderTotalAfterDiscount() {
      return this.positionsSubtotal - this.orderDiscountAmount;
    },
    hasOrderDiscount() {
      return this.numberOrZero(this.orderForm.discount_pct) > 0;
    },
    hasUnsavedChanges() {
      return this.canManageOrders && this.savedSnapshot !== this.currentSnapshot();
    },
    counterpartyModalTitle() {
      return this.counterpartyModalRole === 'supplier' ? 'Add Supplier' : 'Add Customer';
    }
  },

  created() {
    this.selectedId = this.$route.params.id ? +this.$route.params.id : null;
    this.resetForm();
    this.fetchAux()
      .then(async () => {
        if (this.isEdit) {
          await Promise.all([
            this.fetchOrder(),
            this.fetchOrderItems(),
            this.fetchRelatedDocuments(),
          ]);
          this.normalizeDiscountState();
          this.updateSavedSnapshot();
        } else {
          this.updateSavedSnapshot();
        }
      });
  },

  watch: {
    '$route.params.id'(val) {
      this.selectedId = val ? +val : null;
      this.resetForm();
      if (this.isEdit) {
        Promise.all([
          this.fetchOrder(),
          this.fetchOrderItems(),
          this.fetchRelatedDocuments(),
        ]).then(() => {
          this.normalizeDiscountState();
          this.updateSavedSnapshot();
        });
      } else {
        this.updateSavedSnapshot();
      }
    }
  },

  beforeRouteLeave(to, from, next) {
    if (this.suppressLeaveGuard) {
      next();
      return;
    }
    this.confirmUnsavedChanges({ skipRedirect: true })
      .then(canLeave => next(canLeave))
      .catch(() => next(false));
  },

  methods: {
    /* ——————— API ——————— */

    async fetchAux() {
      try {
        const [
          customerRes,
          supplierRes,
          stRes,
          catRes,
          unitRes
        ] = await Promise.all([
          axios.get('/api/counterparties/options/', { params: { role: 'customer' } }),
          axios.get('/api/counterparties/options/', { params: { role: 'supplier' } }),
          axios.get('/api/customer-order-statuses/'),
          axios.get('/api/product-category/'),
          axios.get('/api/units/'),
        ]);
        this.customers = customerRes.data;
        this.suppliers = supplierRes.data;
        this.statuses = stRes.data;
        this.categories = catRes.data;
        this.units = unitRes.data;
      } catch (e) {
        console.error(e);
        showNotice('Unable to load reference data.');
      }
    },

    openCounterpartyModal(role) {
      this.counterpartyModalRole = role;
      this.showCounterpartyModal = true;
    },

    onCounterpartySaved(counterparty) {
      if (counterparty.is_customer && !this.customers.some(item => item.id === counterparty.id)) {
        this.customers.push(counterparty);
      }
      if (counterparty.is_supplier && !this.suppliers.some(item => item.id === counterparty.id)) {
        this.suppliers.push(counterparty);
      }
      if (counterparty.is_customer) {
        this.orderForm.customer_id = counterparty.id;
      }
      this.showCounterpartyModal = false;
    },

    async fetchOrder() {
      try {
        const r = await axios.get(`/api/customer-order/${this.selectedId}/`);
        const o = r.data;
        this.orderForm = {
          ...this.defaultForm,
          ...o,
          responsible_id: o.responsible?.id || '', status_id: o.status?.id,
          customer_id: o.customer?.id,
          shipping_address: o.shipping_address,
          discount_pct: this.rateToPercent(o.discount_pct),
        };
        this.existingAttachments = o.attachments || [];
      } catch (e) {
        console.error(e);
        showNotice('Unable to load order.');
      }
    },

    async fetchOrderItems() {
      if (!this.selectedId) return;
      const { data } = await axios.get('/api/customer-order-items/', {
        params: { order: this.selectedId }
      });
      this.orderItems = data.map(this.normalizeOrderItem);
    },

    async fetchRelatedDocuments() {
      if (!this.selectedId) return;
      const { data } = await axios.get(`/api/customer-order/${this.selectedId}/related-documents/`);
      this.relatedRoot = data.root;
      this.relatedDocs = data.children || [];
    },

    async saveOrder(options = {}) {
      const silent = options?.silent === true;
      const skipRedirect = options?.skipRedirect === true;
      if (!this.orderForm.customer_id) {
        if (!silent) {
          showNotice('Select a customer before saving the order.');
        }
        return null;
      }
      if (this.isEdit && !this.hasUnsavedChanges) {
        if (!silent) this.showSaveToast('No changes to save');
        return this.orderForm;
      }
      this.isSaving = true;
      try {
        const pendingItems = this.selectedId ? [] : [...this.orderItems];
        const fd = new FormData();
        const fields = [
          'order_number',
          'responsible_id', 'status_id',
          'customer_id',
          'planned_receipt_date',
          'shipment_date',
          'shipping_address',
          'customer_comment',
          'internal_comment'
        ];
        fields.forEach(k => {
          if (k === 'planned_receipt_date' && this.orderForm.planned_receipt_date_from_suppliers) return;
          const v = this.orderForm[k];
          if (v != null && (v !== '' || ['customer_comment', 'internal_comment', 'planned_receipt_date'].includes(k))) fd.append(k, v);
        });
        fd.append('discount_pct', this.hasLineDiscounts ? '0.0000' : this.percentToRate(this.orderForm.discount_pct));
        this.attachments.forEach(f => fd.append('attachments', f));
        const cfg = { headers: { 'Content-Type': 'multipart/form-data' } };
        let res;
        if (this.isEdit) {
          const wantsOrderDiscount = !this.hasLineDiscounts && this.numberOrZero(this.orderForm.discount_pct) > 0;
          const needsOrderDiscountReset = wantsOrderDiscount && this.savedSnapshotHasLineDiscounts();
          if (needsOrderDiscountReset) {
            const clearOrderDiscountFd = new FormData();
            fields.forEach(k => {
              const v = this.orderForm[k];
              if (v != null && (v !== '' || ['customer_comment', 'internal_comment', 'planned_receipt_date'].includes(k))) clearOrderDiscountFd.append(k, v);
            });
            clearOrderDiscountFd.append('discount_pct', '0.0000');
            await axios.patch(`/api/customer-order/${this.selectedId}/`, clearOrderDiscountFd, cfg);
          }
          if (!needsOrderDiscountReset) {
            res = await axios.patch(`/api/customer-order/${this.selectedId}/`, fd, cfg);
          }
          this.orderForm = {
            ...this.orderForm,
            ...(res?.data || {}),
            discount_pct: res?.data ? this.rateToPercent(res.data.discount_pct) : this.orderForm.discount_pct,
          };
          const currentExistingIds = this.orderItems
            .filter(item => !String(item.id).startsWith('tmp-'))
            .map(item => item.id);
          const removedIds = this.savedItemIds.filter(id => !currentExistingIds.includes(id));
          for (const itemId of removedIds) {
            await axios.delete(`/api/customer-order-items/${itemId}/`);
          }
          for (const item of this.orderItems) {
            if (String(item.id).startsWith('tmp-')) {
              await axios.post('/api/customer-order-items/', {
                order: this.selectedId,
                product_id: item.product.id,
                quantity: item.quantity,
                unit_sale_price: item.unit_sale_price,
                discount_pct: this.percentToRate(item.discount_percent),
                comment: item.comment || '',
              });
            } else {
              await axios.patch(`/api/customer-order-items/${item.id}/`, {
                quantity: item.quantity,
                unit_sale_price: item.unit_sale_price,
                discount_pct: this.percentToRate(item.discount_percent),
                comment: item.comment || '',
              });
            }
          }
          await this.fetchOrderItems();
          if (needsOrderDiscountReset) {
            res = await axios.patch(`/api/customer-order/${this.selectedId}/`, fd, cfg);
            this.orderForm = {
              ...this.orderForm,
              ...res.data,
              discount_pct: this.rateToPercent(res.data.discount_pct),
            };
          }
          if (!silent) this.showSaveToast('Order saved');
        } else {
          res = await axios.post('/api/customer-order/', fd, cfg);
          const newOrderId = res.data.id;
          for (const item of pendingItems) {
            await axios.post('/api/customer-order-items/', {
              order: newOrderId,
              product_id: item.product.id,
              quantity: item.quantity,
              unit_sale_price: item.unit_sale_price,
              discount_pct: this.percentToRate(item.discount_percent),
              comment: item.comment || '',
            });
          }
          this.selectedId = newOrderId;
          this.orderForm = {
            ...this.defaultForm,
            ...res.data,
            responsible_id: res.data.responsible?.id || '', status_id: res.data.status?.id,
            customer_id: res.data.customer?.id,
            discount_pct: this.rateToPercent(res.data.discount_pct),
          };
          if (!silent) this.showSaveToast('Order created');
          if (!skipRedirect) {
            this.suppressLeaveGuard = true;
            await this.$router.replace(`/customer-orders/${newOrderId}`);
            this.suppressLeaveGuard = false;
          }
          await this.fetchOrderItems();
        }
        this.attachments = [];
        this.paymentRevision++;
        this.updateSavedSnapshot();
        return res.data;
      } catch (e) {
        console.error(e.response?.data || e);
        const message = this.formatError(e.response?.data) || 'Unable to save order.';
        showNotice(message);
        if (silent) return null;
        return null;
        showNotice('Unable to save order.');
      } finally {
        this.isSaving = false;
      }
    },

    async sendToCustomer() {
      if (!this.isEdit || !this.orderItems.length || this.hasUnsavedChanges) return;
      if (!await askAction('Send order to customer?')) return;
      this.isSending = true;
      try {
        const { data } = await axios.post(`/api/customer-order/${this.selectedId}/send/`);
        this.orderForm.sent_at = data.sent_at || new Date().toISOString();
        await this.refreshPaymentFiles();
        clearCacheByPrefix('customer-orders:');
        this.updateSavedSnapshot();
        this.showSaveToast('Order sent');
      } catch (e) {
        console.error(e);
        await this.refreshPaymentFiles();
        showNotice(this.formatError(e.response?.data) || 'Unable to send order.');
      } finally {
        this.isSending = false;
      }
    },

    async saveBeforePayment() {
      if (!this.hasUnsavedChanges) return true;
      return Boolean(await this.saveOrder({silent:true,skipRedirect:true}));
    },
    async refreshPaymentFiles() {
      const id = this.selectedId;
      const {data} = await axios.get(`/api/customer-order/${id}/`);
      if (id !== this.selectedId) return;
      this.existingAttachments = data.attachments || [];
      this.orderForm.updated_at = data.updated_at;
      this.orderForm.updated_by = data.updated_by;
    },
    async downloadPaymentFile(att) {
      try {
        const {data} = await axios.get(att.file,{responseType:'blob'});
        const url = URL.createObjectURL(data);
        const link = document.createElement('a'); link.href=url; link.download=this.attachmentName(att); link.click();
        window.setTimeout(()=>URL.revokeObjectURL(url),1000);
      } catch(e) {showNotice(this.formatError(e.response?.data) || this.$t('Unable to download document.'));}
    },

    async createSupplierOrders() {
      if (!this.selectedId) return;
      this.isCreatingSupplierOrders = true;
      try {
        await axios.post(`/api/customer-order/${this.selectedId}/create-supplier-orders/`);
        await this.fetchRelatedDocuments();
        this.activeTab = 'docs';
      } catch (e) {
        console.error(e.response?.data || e);
        showNotice(e.response?.data?.detail || 'Unable to create supplier orders');
      } finally {
        this.isCreatingSupplierOrders = false;
      }
    },

    async deleteAttachment(id) {
      if (!await confirmDelete('Delete this file?')) return;
      try {
        await axios.delete(`/api/customer-order/${this.selectedId}/attachments/${id}/`);
        this.existingAttachments = this.existingAttachments.filter(a => a.id !== id);
        clearCacheByPrefix('customer-orders:');
      } catch (e) {
        console.error(e);
        showNotice(this.formatError(e.response?.data) || this.$t('Unable to delete file.'));
      }
    },

    async fetchProductSuggestions() {
      if (this.positionSearch.length < 1) {
        this.productSuggestions = [];
        return;
      }
      const { data } = await axios.get('/api/products/', {
        params: { search: this.positionSearch }
      });
      this.productSuggestions = Array.isArray(data) ? data : (data.results || []);
    },

    async addPosition(product) {
      this.orderItems.push({
        id: `tmp-${Date.now()}-${product.id}`,
        product,
        quantity: 1,
        unit_sale_price: this.numberOrZero(product.sale_price),
        discount_percent: 0,
        comment: '',
      });
      this.positionSearch = '';
      this.productSuggestions = [];
    },

    openProductModalForEdit(product) {
      this.editingProduct = product;
      this.addProductToOrderAfterSave = false;
      this.showProductModal = true;
    },

    openProductModalWithName() {
      this.editingProduct = { name: this.positionSearch };
      this.addProductToOrderAfterSave = true;
      this.showProductModal = true;
    },

    async removeItem(itemId) {
      if (!await confirmDelete('Remove this position from the order?')) return;
      this.orderItems = this.orderItems.filter(item => item.id !== itemId);
    },

    async updatePosition(item) {
      item.quantity = this.formatQuantityInput(item.quantity);
      item.unit_sale_price = this.formatQuantityInput(item.unit_sale_price);
      if (this.hasOrderDiscount && this.numberOrZero(item.discount_percent) > 0) {
        item.discount_percent = 0;
        showNotice('Remove the order discount before setting a product discount.');
      }
    },

    async onProductSaved(product) {
      this.showProductModal = false;
      this.positionSearch = '';
      this.productSuggestions = [];
      if (!this.addProductToOrderAfterSave) {
        this.orderItems = this.orderItems.map(item =>
          item.product?.id === product.id ? { ...item, product } : item
        );
        this.addProductToOrderAfterSave = false;
        return;
      }
      this.addProductToOrderAfterSave = false;
      if (!this.selectedId) {
        this.orderItems.push({
          id: `tmp-${Date.now()}-${product.id}`,
          product,
          quantity: 1,
          unit_sale_price: this.numberOrZero(product.sale_price),
          discount_percent: 0,
          comment: '',
        });
        return;
      }
      this.orderItems.push({
        id: `tmp-${Date.now()}-${product.id}`,
        product,
        quantity: 1,
        unit_sale_price: this.numberOrZero(product.sale_price),
        discount_percent: 0,
        comment: '',
      });
    },

    onReferenceCreated({ type, item }) {
      const lists = {
        category: this.categories,
        unit: this.units,
        supplier: this.suppliers,
      };
      const list = lists[type];
      if (list && !list.some(existing => existing.id === item.id)) {
        list.push(item);
      }
    },

    /* ——————— Навигация и UI ——————— */

    goBack() {
      this.leaveToOrders();
    },
    async leaveToOrders() {
      this.$router.push('/customer-orders');
    },
    async confirmUnsavedChanges(saveOptions = {}) {
      if (!this.hasUnsavedChanges) return true;
      const choice = await chooseExit();
      if (choice === 'save') {
        const saved = await this.saveOrder({ silent: false, ...saveOptions });
        return !!saved;
      }
      return choice === 'discard';
    },
    showSaveToast(message) {
      this.saveToast = message;
      if (this.saveToastTimer) clearTimeout(this.saveToastTimer);
      this.saveToastTimer = setTimeout(() => {
        this.saveToast = '';
        this.saveToastTimer = null;
      }, 1800);
    },

    resetForm() {
      this.orderForm = { ...this.defaultForm };
      this.existingAttachments = [];
      this.attachments = [];
      this.orderItems = [];
      this.relatedRoot = null;
      this.relatedDocs = [];
    },
    normalizeDiscountState() {
      if (this.hasLineDiscounts) {
        this.orderForm.discount_pct = 0;
      }
    },
    currentSnapshot() {
      return JSON.stringify({
        order: {
          responsible_id: this.orderForm.responsible_id || '',
          status_id: this.orderForm.status_id || '',
          customer_id: this.orderForm.customer_id || '',
          planned_receipt_date: this.orderForm.planned_receipt_date || '',
          shipment_date: this.orderForm.shipment_date || '',
          shipping_address: this.orderForm.shipping_address || '',
          customer_comment: this.orderForm.customer_comment || '',
          internal_comment: this.orderForm.internal_comment || '',
          discount_pct: this.hasLineDiscounts ? 0 : this.numberOrZero(this.orderForm.discount_pct),
        },
        items: this.orderItems.map(item => ({
          id: item.id,
          product_id: item.product?.id,
          quantity: this.numberOrZero(item.quantity),
          unit_sale_price: this.numberOrZero(item.unit_sale_price),
          discount_percent: this.numberOrZero(item.discount_percent),
          comment: item.comment || '',
        })),
        attachments: this.attachments.map(file => file.name),
      });
    },
    savedSnapshotHasLineDiscounts() {
      try {
        const snapshot = JSON.parse(this.savedSnapshot || '{}');
        return (snapshot.items || []).some(item => this.numberOrZero(item.discount_percent) > 0);
      } catch {
        return false;
      }
    },
    resetSalePrice(item) {
      item.unit_sale_price = this.numberOrZero(item.product?.sale_price);
    },
    updateSavedSnapshot() {
      this.savedSnapshot = this.currentSnapshot();
      this.savedItemIds = this.orderItems
        .filter(item => !String(item.id).startsWith('tmp-'))
        .map(item => item.id);
    },

    formatDate(v) {
      return v ? new Date(v).toLocaleString() : '—';
    },

    /* ——————— История изменений ——————— */

    async openHistory() {
      if (!this.isEdit) return;
      try {
        this.historyLogs = (await axios.get(`/api/customer-order/${this.selectedId}/history/`)).data;
        this.showHistoryModal = true;
      } catch {
        showNotice('Unable to load change history.');
      }
    },
    closeHistory() {
      this.showHistoryModal = false;
    },

    async openProductHistory() {
      const productId = this.editingProduct?.id;
      if (!productId) return;
      try {
        this.productHistoryLogs = (await axios.get(`/api/products/${productId}/history/`)).data;
        this.showProductHistoryModal = true;
      } catch (e) {
        console.error(e);
        showNotice('Unable to load product history.');
      }
    },
    closeProductHistory() {
      this.showProductHistoryModal = false;
    },

    /* ——————— Helpers ——————— */

    formatHistoryValue(field, value) {
      if (field === 'status_id') return this.$auditDirectory(this.statuses.find(s => String(s.id) === String(value)), 'customerOrderStatus');
      return this.$auditBoolean(field, value);
    },
    fieldLabel(k) {
      const m = {
        order_number: 'Order#',
        status_id: 'Status',
        customer_id: 'Customer',
        planned_receipt_date: 'Plan Receipt',
        production_due_date: 'Production Due',
        responsible: 'Responsible', shipment_date: 'Shipment',
        shipping_address: 'Address',
        customer_comment: 'Comment to customer',
        internal_comment: 'Order comment',
        item_unit_sale_price: 'Item sale price',
        customer_payment: 'Order payment',
        sent_pdf: 'Sent commercial offer',
        payment_attachment: 'Payment document',
      };
      return this.$t(m[k] || { attachment: 'Attachment', is_archived: 'Archived' }[k] || k);
    },
    productFieldLabel(key) {
      const map = {
        name: 'Name',
        sku: 'SKU',
        description: 'Description',
        category_id: 'Category',
        unit_id: 'Unit',
        supplier_id: 'Supplier',
        quantity: 'Quantity',
        purchase_price: 'Purchase Price',
        sale_price: 'Sale Price',
        image: 'Image',
      };
      return this.$t(map[key] || { is_archived: 'Archived', is_stock_item: 'Warehouse item', minimum_stock: 'Minimum stock', average_monthly_consumption: 'Average monthly consumption' }[key] || key);
    },
    formatProductHistoryValue(field, val) {
      if (field === 'category_id') {
        const category = this.categories.find(x => String(x.id) === String(val));
        return this.$auditDirectory(category, 'category');
      }
      if (field === 'unit_id') {
        const unit = this.units.find(x => String(x.id) === String(val));
        return this.$auditDirectory(unit, 'unit');
      }
      if (field === 'supplier_id') {
        const supplier = this.suppliers.find(x => String(x.id) === String(val));
        return supplier ? supplier.name : '—';
      }
      if (field === 'image') {
        return val ? val.split('/').pop() : '—';
      }
      return this.$auditBoolean(field, val);
    },
    normalizeOrderItem(item) {
      return {
        ...item,
        quantity: this.formatQuantityInput(item.quantity),
        unit_sale_price: this.numberOrZero(item.unit_sale_price ?? item.product?.sale_price),
        discount_percent: this.rateToPercent(item.discount_pct),
      };
    },
    itemUnitSalePrice(item) {
      return Number(item.unit_sale_price ?? item.product?.sale_price ?? 0);
    },
    itemTotalAfterDiscount(item) {
      const price = this.itemUnitSalePrice(item);
      const quantity = this.numberOrZero(item.quantity);
      const discount = this.numberOrZero(item.discount_percent) / 100;
      return price * quantity * (1 - discount);
    },
    numberOrZero(value) {
      const numberValue = Number(String(value ?? 0).replace(',', '.'));
      return Number.isFinite(numberValue) ? numberValue : 0;
    },
    percentToRate(value) {
      return (this.numberOrZero(value) / 100).toFixed(4);
    },
    rateToPercent(value) {
      return Number((this.numberOrZero(value) * 100).toFixed(2));
    },
    formatQuantityInput(value) {
      return this.numberOrZero(value);
    },
    formatMoney(value) {
      return this.numberOrZero(value).toLocaleString(undefined, {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });
    },
    attachmentName(att) {
      if (att.file_name) return att.file_name;
      const rawName = att.file ? att.file.split('/').pop() : '';
      try {
        return decodeURIComponent(rawName);
      } catch {
        return rawName;
      }
    },
    formatError(data) {
      if (!data) return '';
      if (typeof data === 'string') return data;
      if (data.detail || data.error) return data.detail || data.error;
      return Object.values(data).flat().join(' ');
    },
  }
};
</script>

<style scoped>
.modal-backdrop { display: none; }
.modal-backdrop.show { display: block; }
.order-payment-row { display:flex; justify-content:flex-end; align-items:flex-start; min-width:0; min-height:52px; }
.order-actions {
  display: flex;
  align-items: flex-start;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.send-action {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
}
.sent-note {
  margin-top: 0.25rem;
  color: #557066;
  font-size: 0.76rem;
  line-height: 1.1;
  white-space: nowrap;
}
.modal-fade-enter-active, .modal-fade-leave-active {
  transition: opacity .3s, transform .3s;
}
.modal-fade-enter-from, .modal-fade-leave-to {
  opacity: 0; transform: translateY(-10px);
}
.history-modal-body {
  max-height: calc(100vh - 220px);
  overflow-y: auto;
}
.attachment-list { list-style: none; padding-left: 0; }
.attachment-list li { margin-bottom: .25rem; }
.attachment-list a {
  display: inline-block; max-width: 100%;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.product-suggestion {
  cursor: pointer;
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.35;
}
.product-suggestion:hover {
  background-color: #eef5ff;
}
.product-suggestions-list {
  z-index: 1000;
  max-width: 100%;
  max-height: 260px;
  overflow-y: auto;
  overflow-x: hidden;
}
.compact-position-search {
  max-width: 520px;
}
.compact-text-field {
  max-width: 760px;
}
.compact-files-block,
.compact-position-notice {
  max-width: 520px;
}
.quick-add-toggle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  padding-right: 0;
  padding-left: 0;
  font-weight: 600;
  line-height: 1;
}
.order-form-grid > [class*="col-"]:not(.col-12) {
  flex: 0 0 auto;
  width: min(100%, 260px);
}
.order-form-grid > .col-12 textarea {
  width: 100%;
}
.product-link {
  color: #0d6efd;
  cursor: pointer;
}
.product-link:hover {
  color: #0a58ca;
  text-decoration: underline;
}
.positions-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 1rem;
  align-items: start;
}
.positions-table-wrap {
  min-width: 0;
  overflow-x: auto;
}
.positions-table {
  table-layout: fixed;
  min-width: 760px;
}
.positions-table th,
.positions-table td {
  white-space: nowrap;
}
.positions-table th.product-col,
.positions-table td.product-col {
  width: auto;
  white-space: normal;
  overflow-wrap: anywhere;
  word-break: break-word;
}
.qty-input {
  width: 64px;
  text-align: center;
}
.discount-input {
  width: 78px;
  text-align: center;
}
.unit-col {
  width: 76px;
}
.qty-col {
  width: 84px;
}
.action-col {
  width: 48px;
  text-align: center;
}
.discount-col {
  width: 108px;
}
.money-col {
  width: 118px;
}
.position-remove-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  line-height: 1;
}
.order-totals {
  position: sticky;
  top: 82px;
  padding: 0.85rem 1rem;
  border: 1px solid #edf0f2;
  border-radius: 0.375rem;
  background: #f8f9fa;
}
.total-row {
  padding-top: 0.65rem;
  border-top: 1px solid #dee2e6;
  color: #2f455c;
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
@media (max-width: 992px) {
  .positions-layout {
    grid-template-columns: 1fr;
  }
  .order-totals {
    position: static;
    max-width: 360px;
    margin-left: auto;
  }
}
</style>
