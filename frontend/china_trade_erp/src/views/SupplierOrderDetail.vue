<template>
  <div class="container mt-4 order-detail-page">
    <!-- Заголовок + «Назад» -->
    <div class="d-flex flex-wrap justify-content-between align-items-start gap-3 mb-3">
      <div class="order-heading">
      <h1 class="order-detail-title"><button type="button" class="btn btn-sm btn-outline-secondary me-2" :title="$t('Back to Orders')" :aria-label="$t('Back to Orders')" @click="goBack"><i class="bi bi-arrow-left" aria-hidden="true"></i></button>{{ $t(isSamples ? 'Sample order' : 'Supplier order') }} <span v-if="isEdit" class="text-nowrap" :title="$t('Automatically assigned order number')">№{{ orderForm.order_number }}</span><small v-else class="text-muted">{{ $t('New Order') }}</small></h1>
        <OrderResponsible v-model="orderForm.responsible_id" :person="orderForm.responsible" kind="supplier" :new-order="!isEdit" :disabled="!canManageOrders" @selected="orderForm.responsible = $event" />
      </div>
      <div class="order-actions">
        <ChatShareButton v-if="selectedId" type="supplier_order" :record-id="Number(selectedId)" :title="`Заказ поставщику №${orderForm.order_number || selectedId}`" />
        <RelatedChatsButton v-if="selectedId" type="supplier_order" :record-id="Number(selectedId)" :title="`Заказ поставщику №${orderForm.order_number || selectedId}`" />
        <div v-if="canManageOrders" class="send-action">
        <button
            class="btn btn-primary"
            :disabled="isSending || !isEdit || !orderItems.length || hasUnsavedChanges"
            :title="$t(!orderItems.length ? 'Add at least one position before sending the order.' : (hasUnsavedChanges ? 'Save changes before sending the order.' : ''))"
            @click="sendToSupplier"
        >
          {{ $t(isSending ? 'Sending...' : 'Send to Supplier') }}
        </button>
          <div v-if="orderForm.sent_at" class="sent-note">
            {{ $t('Sent') }} {{ formatDate(orderForm.sent_at) }}
          </div>
        </div>
        <div v-if="canManageOrders" class="dropdown order-links-dropdown"
            @pointerenter="$event.pointerType === 'mouse' && (linksMenuOpen = !supplierLinksDisabled)" @pointerleave="linksMenuOpen = false"
            @keydown.esc="linksMenuOpen = false" @focusout="onLinksMenuFocusOut">
          <button type="button" class="btn btn-outline-primary dropdown-toggle"
              :disabled="supplierLinksDisabled || isCopyingSupplierLink || isPreparingPayment" :aria-expanded="linksMenuOpen && !supplierLinksDisabled"
              aria-haspopup="true" @click="linksMenuOpen = !linksMenuOpen">
            <i class="bi bi-link-45deg me-1"></i>{{ $t('Links') }}
          </button>
          <ul v-if="linksMenuOpen && !supplierLinksDisabled" class="dropdown-menu dropdown-menu-end show">
            <li><button type="button" class="dropdown-item" :disabled="isCopyingSupplierLink"
                :title="$t('Supplier can upload a proforma, amount, tracking number and shipment date.')"
                @click="copySupplierLink">{{ $t('Supplier link') }}</button></li>
            <li v-if="canPreparePayment"><button type="button" class="dropdown-item" :disabled="paymentActionsDisabled || isPreparingPayment"
                @click="copyPaymentLink">{{ $t('Payment link') }}</button></li>
            <li v-if="canManageOrders && canViewPurchasePrice"><button type="button" class="dropdown-item" :disabled="isCopyingLogisticsLink"
                @click="copyLogisticsLink">{{ $t('Logistics link') }}</button></li>
          </ul>
        </div>
        <button v-if="canManageOrders || canReceiveOrder" type="button" class="btn btn-success" :disabled="isSaving" @click="saveOrder">
          {{ isSaving ? $t('Saving...') : (isEdit ? $t('Update Order') : $t('Create Order')) }}
        </button>
      </div>
    </div>
    <transition name="save-toast">
      <div v-if="saveToast" class="save-toast" :class="{ 'save-toast-error': saveToastError }">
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
        >{{ $t('Order') }} </button>
      </li>
      <li class="nav-item">
        <button
            class="nav-link"
            :class="{ active: activeTab==='positions' }"
            @click="activeTab = 'positions'"
        >{{ $t('Positions') }} <span class="badge bg-secondary ms-1">{{ orderItems.length }}</span>
        </button>
      </li>
      <li v-if="!isSamples" class="nav-item">
        <button
            class="nav-link"
            :class="{ active: activeTab==='docs' }"
            @click="activeTab = 'docs'"
        >{{ $t('Related documents') }} <span class="badge bg-secondary ms-1">{{ relatedDocsCount }}</span>
        </button>
      </li>
      <li class="nav-item">
        <button
            class="nav-link"
            :class="{ active: activeTab==='files' }"
            @click="activeTab = 'files'"
        >{{ $t('Files') }} <span class="badge bg-secondary ms-1">{{ filesCount }}</span>
        </button>
      </li>
    </ul>

    <div v-if="orderForm.payment_state && orderForm.payment_state.email_status !== 'sent'" class="alert alert-warning py-2 small d-flex flex-wrap align-items-center gap-2" role="status">
      <span>{{ $t('Payment receipt saved. The supplier email has not been confirmed as sent.') }}</span>
      <button v-if="canPreparePayment" type="button" class="btn btn-sm btn-outline-dark" :disabled="isRetryingPaymentEmail" @click="retryPaymentEmail">{{ $t('Retry email') }}</button>
    </div>

    <!-- Форма (показывается, пока не открыта история) -->
    <transition name="fade">
      <div v-if="activeTab==='order'">
        <!-- ▼ AUDIT-BLOCK (клик — открываем историю) ▼ -->
        <button v-if="isEdit" type="button" class="order-audit-line" @click="openHistory">
          <span>{{ $t('Updated By:') }} {{ $auditActor(orderForm.updated_by) }} · {{ formatDate(orderForm.updated_at) }}</span>
          <span class="text-primary"><i class="bi bi-clock-history me-1"></i>{{ $t('Change History') }}</span>
        </button>
        <!-- ▲ AUDIT-BLOCK ▲ -->

        <!-- ▼ ФОРМА ЗАКАЗА (полностью из исходного файла) ▼ -->
        <form @submit.prevent="saveOrder">
          <fieldset :disabled="!canManageOrders && !canReceiveOrder" class="p-0 m-0 border-0">
          <div class="order-form-sections">
<section class="order-field-section"><h2>{{ $t('Order details') }}</h2><div class="row g-2">
<div class="col-12 col-md-6 col-xl-4">
                <label class="form-label small">{{ $t('Supplier') }}<span class="required-marker" aria-hidden="true">*</span></label>
                <div class="input-group input-group-sm">
                  <SearchableCounterpartySelect
                      :disabled="!canManageOrders"
                      v-model="orderForm.supplier_id"
                      :options="suppliers"
                      :placeholder="$t('Select supplier...')"
                      size="sm"
                  />
                  <IconButton
                      :disabled="!canManageOrders"
                      icon="plus-lg"
                      variant="outline-secondary"
                      size="sm"
                      :title="$t('Create supplier')"
                      @click="openCounterpartyModal('supplier')"
                  />
                </div>
              </div>
<div v-if="!isSamples" class="col-12 col-md-6 col-xl-4">
                <label class="form-label small">{{ $t('Customer') }}</label>
                <div class="input-group input-group-sm">
                  <SearchableCounterpartySelect
                      :disabled="!canManageOrders"
                      v-model="orderForm.customer_id"
                      :options="customers"
                      :placeholder="$t('Select customer...')"
                      size="sm"
                  />
                  <IconButton
                      :disabled="!canManageOrders"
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
                <StatusSelect kind="supplier" v-model="orderForm.status_id" :statuses="editableStatuses" size="sm" />
              </div>
<div v-if="isSamples" class="col-12 col-md-6 col-xl-4">
                <label for="sample-trip" class="form-label small">{{ $t('Trip / exhibition / meeting') }}</label>
                <input :disabled="!canManageOrders" id="sample-trip" v-model.trim="orderForm.trip_name" maxlength="255" class="form-control form-control-sm"
                    :placeholder="$t('For example: Guangzhou exhibition')" />
              </div>
</div></section>
<section v-if="!isSamples" class="order-field-section"><h2>{{ $t('Production and deadlines') }}</h2><div class="row g-2">
<div v-if="!isSamples" class="col-12 col-md-6 col-xl-4">
                <label class="form-label small">{{ $t('Production Due') }}</label>
                <input :disabled="!canManageOrders" v-model="orderForm.production_due_date" type="date" class="form-control form-control-sm"/>
              </div>
<div v-if="!isSamples" class="col-12 col-md-6 col-xl-4">
                <label class="form-label small">{{ $t('Plan Receipt') }}</label>
                <input :disabled="!canManageOrders" v-model="orderForm.planned_receipt_date" type="date" class="form-control form-control-sm"/>
              </div>
</div></section>
<section class="order-field-section"><h2>{{ $t('Payment') }}</h2><div class="row g-2 align-items-center">
<div v-if="canViewPurchasePrice" class="col-12 col-md-4">
                <label class="form-label small">{{ $t('Amount') }}, {{ purchaseCurrency }}</label>
                <input v-model="orderForm.amount_cny" :title="supplierFieldTitle('amount_cny')" :disabled="!canEditPurchasePrice" type="number" inputmode="decimal" step="0.01" class="money-input form-control form-control-sm"/>
              </div>
<div v-if="canViewPurchasePrice" class="col-12 col-md-4">
  <label class="form-label small">{{ $t('Prepayment') }}, {{ purchaseCurrency }} <HelpHint hint="prepayment" /></label>
  <input v-model="orderForm.prepayment_amount_cny" :disabled="!canEditPurchasePrice || orderForm.payment_plan?.prepayment_received" type="number" inputmode="decimal" step="0.01" class="money-input form-control form-control-sm" />
  <div v-if="orderForm.prepayment_date" class="small text-muted">{{ $t('Prepayment date') }}: {{ orderForm.prepayment_date }}</div>
</div>
<div v-if="canPreparePayment && Number(orderForm.prepayment_amount_cny) > 0" class="col-12 col-md-4">
  <label class="form-label small">{{ $t('Payment purpose') }} <HelpHint hint="payment-stage" /></label>
  <select v-model="paymentPurpose" class="form-select form-select-sm">
    <option value="prepayment">{{ $t('Prepayment') }}</option>
    <option value="balance" :disabled="!orderForm.payment_plan?.prepayment_received">{{ $t('Final payment') }}</option>
  </select>
  <div v-if="paymentPurpose === 'balance'" class="small text-muted">{{ purchaseCurrency }} {{ orderForm.payment_plan?.balance_amount_cny }}</div>
</div>
<div class="col-12 mt-3"><div class="row g-2 align-items-center">
<div class="col-12 col-md-4">
                <label class="form-label small">{{ $t('Payment Date') }}</label>
                <input :disabled="!canManageOrders" v-model="orderForm.payment_date" type="date" class="form-control form-control-sm"/>
              </div>
<div v-if="!isSamples || orderForm.payment_details_qr || qrPreview" class="col-12 col-md-4 payment-qr-col d-flex flex-column align-items-center">
                <label class="form-label small">{{ $t('Payment QR') }}</label>
                <div
                    v-if="orderForm.payment_details_qr || qrPreview"
                    class="qr-preview-box mt-2"
                    :title="$t('Open QR')"
                    @click="showQr(qrPreview || orderForm.payment_details_qr)"
                >
                  <img
                      :src="qrPreview || orderForm.payment_details_qr"
                      class="qr-preview-image"
                      alt="Payment QR"
                  />
                </div>
                <div v-else class="text-muted">—</div>
                <button v-if="canPreparePayment" type="button" class="btn btn-sm btn-outline-primary mt-2"
                    :disabled="paymentActionsDisabled || isPreparingPayment" @click="downloadPaymentCard">{{ $t('Payment card PNG') }}</button>
                <HelpHint v-if="canPreparePayment" hint="payment-card" />
              </div>
<OrderDeposit v-if="isEdit && canPreparePayment" :key="selectedId" :order="orderForm" :purpose="paymentPurpose" :dirty="hasUnsavedChanges" :disabled="isSaving || isPreparingPayment" :before-apply="saveBeforeDeposit" @changed="refreshSupplierFiles" />
</div></div>
</div></section>
<section class="order-field-section"><h2>{{ $t('Delivery') }}</h2><div class="row g-2">
<div class="col-12 col-md-6 col-xl-4">
                <label class="form-label small">{{ $t('Tracking number (within China)') }}</label>
                <input :disabled="!canManageOrders" v-model="orderForm.track_number" :title="supplierFieldTitle('track_number')" class="form-control form-control-sm"/>
              </div>
<div v-if="!isSamples" class="col-12 col-md-6 col-xl-4">
                <label class="form-label small">{{ $t('Shipment') }}</label>
                <input :disabled="!canManageOrders" v-model="orderForm.shipment_date" type="date" class="form-control form-control-sm"/>
              </div>
<div v-if="!isSamples" class="col-12 col-md-6 col-xl-4">
                <label class="form-label small">{{ $t('China Exit Date') }}</label>
                <input :disabled="!canManageOrders" v-model="orderForm.china_exit_date" type="date" class="form-control form-control-sm"/>
              </div>
<div class="col-12 col-md-6 col-xl-4">
                <label class="form-label small">{{ $t('Delivery') }}</label>
                <input v-model="orderForm.delivery_date" type="date" class="form-control form-control-sm"/>
              </div>
<div v-if="!isSamples" class="col-12 col-md-6 col-xl-4">
                <label class="form-label small">{{ $t('Shipping Code (Logistics Code)') }}</label>
                <input :disabled="!canManageOrders" v-model="orderForm.shipping_code" class="form-control form-control-sm"/>
              </div>
<div v-if="!isSamples" class="col-12 col-md-6">
                <label class="form-label small">{{ $t('Shipping Address') }}</label>
                <textarea :disabled="!canManageOrders" v-model="orderForm.shipping_address" class="form-control form-control-sm" rows="2"></textarea>
              </div>
</div></section>
<section class="order-field-section order-comments"><h2>{{ $t('Comments') }}</h2><div class="row g-2">
<div v-if="!isSamples" class="col-12 col-md-6">
                <label class="form-label small">{{ $t('Comment to supplier') }}</label>
                <textarea :disabled="!canManageOrders" v-model="orderForm.supplier_comment" :placeholder="$t('This comment is included in the PDF sent to the supplier.')" class="form-control form-control-sm" rows="2"></textarea>
              </div>
<div class="col-12 col-md-6">
                <label class="form-label small">{{ $t('Order comment') }}</label>
                <textarea :disabled="!canManageOrders" v-model="orderForm.internal_comment" class="form-control form-control-sm" :rows="isSamples ? 2 : 3"></textarea>
              </div>
</div></section>
</div>
          </fieldset>
        </form>
        <!-- ▲ ФОРМА ▲ -->
      </div>
    </transition>
    <transition>
      <div v-if="!isSamples && activeTab==='docs'">
        <RelatedDocumentsTree
            v-if="relatedRoot"
            :root="relatedRoot"
            :children="relatedDocs"
            :highlight-id="selectedId"
            empty-text="No related supplier orders."
        />
        <div v-else class="text-muted py-3"> {{ $t('Parent customer order is not linked.') }} </div>
      </div>
    </transition>
    <transition>
      <div v-if="activeTab==='files'">
        <div class="compact-files-block">
          <label class="form-label small">{{ $t('Attachments') }}</label>
          <input
              v-if="canManageOrders"
              type="file"
              multiple
              class="form-control form-control-sm"
              @change="e => attachments = Array.from(e.target.files)"
          />
          <ul class="mt-2 attachment-list">
            <li v-for="att in existingAttachments" :key="att.id" class="d-flex align-items-center">
              <a
                  :href="att.file"
                  target="_blank"
                  class="flex-grow-1 text-truncate"
              >
                {{ attachmentName(att) }}
              </a>
              <span v-if="att.source === 'payment'" class="small text-muted ms-2 text-nowrap">{{ $t('Payment receipt') }}</span>
              <span v-if="att.source === 'logistics'" class="small text-muted ms-2">{{ $t(att.document_kind === 'tracks' ? 'Tracking list' : 'Logistics waybill') }} · {{ att.waybill }}</span>
              <span v-if="['supplier', 'manager_proforma'].includes(att.source)" class="small text-muted ms-2 text-nowrap">{{ $t('Proforma') }}</span>
              <IconButton
                  v-if="canManageOrders && att.source !== 'logistics'"
                  icon="trash"
                  variant="outline-danger"
                  size="sm"
                  class="ms-2"
                  @click="deleteAttachment(att.id)"
                  :title="$t('Delete attachment')"
              />
            </li>
          </ul>
        </div>
      </div>
    </transition>
    <transition>
      <div v-if="activeTab==='positions'">
        <!-- 1) поиск -->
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
              + Create new product: "{{ positionSearch }}"
            </li>
          </ul>
        </div>

        <!-- 2) существующие позиции -->
        <div class="positions-table-wrap">
          <table class="table table-sm align-middle mb-2 positions-table supplier-positions-table">
            <thead v-if="orderItems.length">
            <tr>
              <th class="product-col">{{ $t('Product') }}</th>
              <th class="qty-col">{{ $t('Qty') }}</th>
              <th class="qty-col">{{ $t('Defect qty') }}</th>
              <th class="unit-col">{{ $t('Unit') }}</th>
              <th v-if="canViewPurchasePrice" class="money-col text-end">{{ $t('Purchase price') }}, {{ purchaseCurrency }}</th>
              <th v-if="canManageOrders" class="action-col"></th>
            </tr>
            </thead>
            <tbody>
            <tr v-for="item in orderItems" :key="item.id">
              <td class="product-col product-link" @click="openProductModalForEdit(item.product)">{{ item.product.name }}
              </td>
              <td class="qty-col">
                <input
                    type="number"
                    step="0.01"
                    class="form-control form-control-sm qty-input"
                    :disabled="!canManageOrders"
                    v-model.number="item.quantity"
                    @change="updatePosition(item)"
                />
              </td>
              <td class="qty-col">
                <input
                    v-model.number="item.defective_quantity"
                    type="number"
                    min="0"
                    :max="item.quantity"
                    step="0.01"
                    class="form-control form-control-sm qty-input"
                    :disabled="!canManageOrders && !canReceiveOrder"
                    @change="updatePosition(item)"
                />
              </td>
              <td class="unit-col">{{ item.product.unit?.name || '—' }}</td>
              <td v-if="canViewPurchasePrice" class="money-col">
                <div class="input-group input-group-sm">
                  <input
                      v-model.number="item.unit_price_cny"
                      type="number" inputmode="decimal"
                      min="0"
                      step="0.01"
                      class="money-input form-control text-end"
                      :disabled="!canEditPurchasePrice"
                      @change="updatePosition(item)"
                  />
                  <IconButton
                      v-if="canEditPurchasePrice"
                      icon="arrow-counterclockwise"
                      variant="outline-secondary"
                      size="sm"
                      :title="$t('Restore product purchase price')"
                      @click="resetPurchasePrice(item)"
                  />
                </div>
              </td>
              <td v-if="canManageOrders" class="action-col">
                <IconButton icon="trash" variant="outline-danger" size="sm" :title="$t('Remove position')" @click="removeItem(item.id)" />
              </td>
            </tr>
            <tr v-if="!orderItems.length">
              <td :colspan="supplierPositionColumnCount" class="text-center text-muted">{{ $t('No positions yet.') }}</td>
            </tr>
            </tbody>
          </table>
        </div>
      </div>
    </transition>

    <!-- ▼ HISTORY-MODAL (не тронут) ▼ -->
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
                  <td>{{ log.external_source ? $t(log.external_kind === 'logistics' ? 'Via logistics link' : log.external_kind === 'payment' ? 'Via payment link' : 'Via supplier link') : $auditActor(log.changed_by) }}</td>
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
    <!-- ▲ HISTORY-MODAL ▲ -->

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
                  <td>{{ log.external_source ? $t(log.external_kind === 'logistics' ? 'Via logistics link' : log.external_kind === 'payment' ? 'Via payment link' : 'Via supplier link') : $auditActor(log.changed_by) }}</td>
                  <td>{{ productFieldLabel(log.field_name) }}</td>
                  <td>{{ formatProductHistoryValue(log.field_name, log.old_value) }}</td>
                  <td>{{ formatProductHistoryValue(log.field_name, log.new_value) }}</td>
                </tr>
                </tbody>
              </table>
              <div v-else class="text-center text-muted py-4">
                {{ $t('No changes found.') }}
              </div>
            </div>
            <div class="modal-footer">
              <button class="btn btn-secondary" @click="closeProductHistory">{{ $t('Close') }}</button>
            </div>
          </div>
        </transition>
      </div>
    </div>
    <div class="modal-backdrop fade history-backdrop" :class="{ show: showProductHistoryModal }"></div>

    <!-- ▼ QR-MODAL ▼ -->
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
    <!-- ▲ QR-MODAL ▲ -->
  </div>
</template>


<script>
import { askAction, chooseExit, showNotice } from '../utils/confirmDelete';
import OrderResponsible from '../components/OrderResponsible.vue';
import { confirmDelete } from '../utils/confirmDelete';
import OrderDeposit from '../components/OrderDeposit.vue';
import axios from '../axios';
import '../styles/orderDetail.css';
import ChatShareButton from '../components/ChatShareButton.vue';
import RelatedChatsButton from '../components/RelatedChatsButton.vue';
import CounterpartyQuickAddModal from "../components/CounterpartyQuickAddModal.vue";
import ProductAddEditModal from "../components/ProductAddEditModal.vue";
import RelatedDocumentsTree from "../components/RelatedDocumentsTree.vue";
import SearchableCounterpartySelect from "../components/SearchableCounterpartySelect.vue";
import StatusSelect from "../components/StatusSelect.vue";
import IconButton from "../components/IconButton.vue";
import { clearCacheByPrefix } from "../utils/pageCache";
import { accessState, hasPermission, PERMISSIONS } from '../access';

export default {
  name: 'SupplierOrderDetail',
  components: { OrderResponsible, OrderDeposit, RelatedChatsButton, ChatShareButton, CounterpartyQuickAddModal, ProductAddEditModal, RelatedDocumentsTree, SearchableCounterpartySelect, StatusSelect, IconButton},
  data() {
    return {
      isSending: false,
      linksMenuOpen: false,
      isCopyingLogisticsLink: false,
      isCopyingSupplierLink: false,
      isPreparingPayment: false,
      paymentPurpose: 'prepayment',
      isRetryingPaymentEmail: false,
      activeTab: 'order',
      suppressLeaveGuard: false,
      showProductModal: false,
      showCounterpartyModal: false,
      counterpartyModalRole: 'supplier',
      editingProduct: null,
      addProductToOrderAfterSave: false,
      orderItems: [],
      relatedRoot: null,
      relatedDocs: [],
      positionSearch: '',
      productSuggestions: [],
      /* вложения */
      attachments: [],
      existingAttachments: [],

      /* справочники */
      suppliers: [],
      categories: [],
      units: [],
      customers: [],
      statuses: [],
      defaultSupplierShippingAddress: '',
      purchaseCnyRate: 1,

      /* форма */
      defaultForm: {
        responsible_id: '', responsible: null,
        trip_name: '', order_number: '', status_id: '', supplier_id: '', customer_id: '',
        planned_receipt_date: '', shipment_date: '', delivery_date: '',
        china_exit_date: '', shipping_address: '', shipping_code: '',
        supplier_comment: '', internal_comment: '', amount_cny: '', prepayment_amount_cny: '', prepayment_date: '', track_number: '',
        logistic_invoice_no: '', production_due_date: '',
        payment_date: '', payment_details_qr: null, sent_at: null
      },
      orderForm: {},

      /* UI-состояния */
      isSaving: false,
      saveToast: '',
      saveToastError: false,
      saveToastTimer: null,
      qrPreview: null,           /* превью только что загруженного QR */
      qrModalUrl: null,
      showQrContent: true,
      historyLogs: [],
      showHistoryModal: false,
      showHistoryContent: false,
      productHistoryLogs: [],
      showProductHistoryModal: false,
      showEditContent: true,

      /* текущее id */
      selectedId: null,
      savedSnapshot: '',
      savedItemIds: [],
    };
  },

  computed: {
    purchaseCurrency() { return this.orderForm.currency_code || (this.suppliers.find(s => String(s.id) === String(this.orderForm.supplier_id))?.type === 'local' ? accessState.user?.company_currency_code : 'CNY') || 'CNY'; },
    editableStatuses() {
      if (this.canManageOrders) return this.statuses;
      return this.statuses.filter(status=>status.code==='received' || String(status.id)===String(this.orderForm.status?.id));
    },
    canReceiveOrder() {
      if (!this.isEdit || this.isSamples || !(this.canManageOrders || hasPermission(PERMISSIONS.SUPPLIER_ORDERS_RECEIVE, accessState.user))) return false;
      const status=this.statuses.find(item=>String(item.id)===String(this.orderForm.status_id)) || this.orderForm.status;
      return status?.code!=='cancelled' && (!status?.closes_supplier_access || status?.code==='received');
    },
    canPreparePayment() { return this.canEditPurchasePrice && this.canViewPurchasePrice; },
    paymentActionsDisabled() {
      const status = this.statuses.find(item => String(item.id) === String(this.orderForm.status_id)) || this.orderForm.status;
      const stageValid = !(Number(this.orderForm.prepayment_amount_cny) > 0) || this.paymentPurpose === 'prepayment' || (this.orderForm.payment_plan?.prepayment_received && Number(this.orderForm.payment_plan.balance_amount_cny) > 0);
      const stage = Number(this.orderForm.prepayment_amount_cny) > 0 ? this.paymentPurpose : 'full';
      const credit = Number(this.orderForm.payment_plan?.deposit_used?.[stage] || 0);
      const due = this.orderForm.payment_plan?.stage_due?.[stage] != null ? Number(this.orderForm.payment_plan.stage_due[stage])
        : stage === 'balance' ? Number(this.orderForm.payment_plan?.balance_amount_cny || 0)
        : Number(stage === 'prepayment' ? this.orderForm.prepayment_amount_cny : this.orderForm.amount_cny) - credit;
      const depositCovered = credit > 0 && due <= 0 && this.orderForm.payment_plan?.completed?.[stage];
      return depositCovered || !stageValid || this.supplierLinksDisabled || this.hasUnsavedChanges || !(Number(this.orderForm.amount_cny) > 0)
        || !(this.qrPreview || this.orderForm.payment_details_qr) || ['in_transit', 'shipped', 'departed_china'].includes(status?.code);
    },
    supplierLinksDisabled() {
      const status = this.statuses.find(item => String(item.id) === String(this.orderForm.status_id))
        || (String(this.orderForm.status?.id) === String(this.orderForm.status_id) ? this.orderForm.status : null);
      return !this.selectedId || !!(status?.closes_supplier_access || ['received', 'cancelled'].includes(status?.code));
    },
    isSamples() { return !!this.$route.meta.samples || !!this.orderForm.is_sample; },
    sectionPath() { return this.isSamples ? '/samples-trips' : '/supplier-orders'; },
    canManageOrders() {
      return hasPermission(PERMISSIONS.SUPPLIER_ORDERS_MANAGE, accessState.user);
    },
    canManageProducts() {
      return hasPermission(PERMISSIONS.PRODUCTS_MANAGE, accessState.user);
    },
    canViewPurchasePrice() {
      return hasPermission(PERMISSIONS.PURCHASE_PRICE_VIEW, accessState.user);
    },
    canEditPurchasePrice() {
      return this.canManageOrders && hasPermission(PERMISSIONS.PURCHASE_PRICE_MANAGE, accessState.user);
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
    supplierPositionColumnCount() {
      return 4 + (this.canViewPurchasePrice ? 1 : 0) + (this.canManageOrders ? 1 : 0);
    },
    isEdit() {
      return !!this.selectedId;
    },
    filesCount() {
      return this.existingAttachments.length + this.attachments.length;
    },
    relatedDocsCount() {
      return this.relatedRoot ? this.relatedDocs.length : 0;
    },
    hasUnsavedChanges() {
      return (this.canManageOrders || this.canReceiveOrder) && this.savedSnapshot !== this.currentSnapshot();
    },
    counterpartyModalTitle() {
      return this.counterpartyModalRole === 'supplier' ? 'Add Supplier' : 'Add Customer';
    }
  },

  created() {
    this.selectedId = this.$route.params.id ? +this.$route.params.id : null;
    this.resetForm();
    if (this.$route.query.supplierData) this.activeTab = this.$route.query.tab === 'files' ? 'files' : 'order';
    this.fetchAux().then(async () => {
      if (this.isEdit) {
        await Promise.all([
          this.fetchOrder(),
          this.fetchOrderItems(),
          this.fetchRelatedDocuments(),
        ]);
      }
      this.updateSavedSnapshot();
    });
  },

  watch: {
    purchaseCurrency: { flush: 'sync', handler(next, previous) {
      if (this.isEdit || !previous || next === previous) return;
      const factor = next === 'CNY' ? 1 / this.purchaseCnyRate : this.purchaseCnyRate;
      for (const item of this.orderItems) item.unit_price_cny = Number((Number(item.unit_price_cny || 0) * factor).toFixed(2));
      for (const field of ['amount_cny','prepayment_amount_cny']) if (this.orderForm[field]) this.orderForm[field] = (Number(this.orderForm[field]) * factor).toFixed(2);
    } },
    supplierLinksDisabled(value) { if (value) this.linksMenuOpen = false; },
    '$route.query.supplierData'(value) {
      if (value) {
        this.activeTab = this.$route.query.tab === 'files' ? 'files' : 'order';
        this.refreshSupplierFiles();
      }
    },
    '$route.params.id'(val) {
      this.linksMenuOpen = false;
      this.selectedId = val ? +val : null;
      this.resetForm();
      if (this.isEdit) {
        Promise.all([
          this.fetchOrder(),
          this.fetchOrderItems(),
          this.fetchRelatedDocuments(),
        ]).then(() => this.updateSavedSnapshot());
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
    this.confirmUnsavedChanges({skipRedirect: true})
      .then(canLeave => next(canLeave))
      .catch(() => next(false));
  },

  methods: {
    orderPurchasePrice(product) { return Number((this.numberOrZero(product?.purchase_price) * (this.purchaseCurrency === 'CNY' ? 1 : Number(this.purchaseCnyRate))).toFixed(2)); },
    supplierFieldTitle(field) {
      const saved = JSON.parse(this.savedSnapshot || '{}').order || {};
      return this.orderForm.field_sources?.[field] === 'supplier'
        && String(this.orderForm[field] || '') === String(saved[field] || '')
        ? this.$t('Uploaded by supplier') : '';
    },
    async copyText(value) {
      try {
        if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(value); return true; }
      } catch { /* Use selection copy if Clipboard API access is unavailable. */ }
      const input = document.createElement('textarea');
      input.value = value; input.setAttribute('readonly', '');
      input.style.cssText = 'position:fixed;left:-9999px;top:0';
      document.body.appendChild(input);
      try { input.select(); return document.execCommand('copy'); }
      finally { input.remove(); }
    },
    async preparePayment() {
      const { data } = await axios.post(`/api/supplier-order/${this.selectedId}/payment-link/`, {purpose:Number(this.orderForm.prepayment_amount_cny) > 0 ? this.paymentPurpose : 'full'});
      return data;
    },
    async copyPaymentLink() {
      this.linksMenuOpen = false;
      if (!this.canPreparePayment || this.paymentActionsDisabled || this.isPreparingPayment) return;
      this.isPreparingPayment = true;
      const orderId = this.selectedId;
      try {
        const data = await this.preparePayment();
        if (orderId !== this.selectedId) return;
        const link = `${(import.meta.env.VITE_PUBLIC_APP_URL || window.location.origin).replace(/\/$/, '')}/payment-upload#${data.fragment}`;
        const copied = await this.copyText(link);
        this.showSaveToast(this.$t(copied ? 'Link copied.' : 'Unable to copy link. Allow clipboard access and try again.'), !copied);
      } catch (error) { this.showSaveToast(this.$t(error.response?.data?.detail || 'Unable to prepare payment.'), true); }
      finally { this.isPreparingPayment = false; }
    },
    async downloadPaymentCard() {
      if (!this.canPreparePayment || this.paymentActionsDisabled || this.isPreparingPayment) return;
      this.isPreparingPayment = true;
      const orderId = this.selectedId;
      try {
        const data = await this.preparePayment();
        const response = await axios.get(data.card_url, {responseType:'blob'});
        if (orderId !== this.selectedId) return;
        const url = URL.createObjectURL(response.data);
        const anchor = document.createElement('a');
        anchor.href = url; anchor.download = `payment_order_${this.orderForm.order_number}.png`;
        document.body.appendChild(anchor); anchor.click(); anchor.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      } catch (error) { this.showSaveToast(this.$t(error.response?.data?.detail || 'Unable to prepare payment.'), true); }
      finally { this.isPreparingPayment = false; }
    },
    async retryPaymentEmail() {
      const state = this.orderForm.payment_state;
      if (!state || !this.canPreparePayment || this.isRetryingPaymentEmail) return;
      const confirmResend = ['uncertain', 'sending'].includes(state.email_status);
      if (confirmResend && !await askAction(this.$t('Check whether the supplier already received the email. Send it again?'))) return;
      this.isRetryingPaymentEmail = true;
      try {
        const {data} = await axios.post(`/api/supplier-order/${this.selectedId}/payment-email/${state.receipt_id}/retry/`, {confirm_resend:confirmResend});
        await this.refreshSupplierFiles();
        this.showSaveToast(this.$t(data.email_status === 'sent' || data.sent ? 'Payment email sent.' : 'Payment email could not be sent.'), !(data.email_status === 'sent' || data.sent));
      } catch (error) { this.showSaveToast(this.$t(error.response?.data?.detail || 'Payment email could not be sent.'), true); }
      finally { this.isRetryingPaymentEmail = false; }
    },
    async copyLogisticsLink() {
      this.linksMenuOpen = false;
      if (this.supplierLinksDisabled || this.isCopyingLogisticsLink) return;
      this.isCopyingLogisticsLink = true;
      const orderId = this.selectedId;
      try {
        const {data} = await axios.post(`/api/supplier-order/${orderId}/logistics-link/`);
        if (orderId !== this.selectedId) return;
        const link = `${(import.meta.env.VITE_PUBLIC_APP_URL || window.location.origin).replace(/\/$/, '')}/logistics-upload#${data.fragment}`;
        const copied = await this.copyText(link);
        this.showSaveToast(this.$t(copied ? 'Link copied.' : 'Unable to copy link. Allow clipboard access and try again.'), !copied);
      } catch { this.showSaveToast(this.$t('Unable to create logistics link.'), true); }
      finally { this.isCopyingLogisticsLink = false; }
    },
    async copySupplierLink() {
      this.linksMenuOpen = false;
      if (this.supplierLinksDisabled || this.isCopyingSupplierLink) return;
      this.isCopyingSupplierLink = true;
      const orderId = this.selectedId;
      try {
        const { data } = await axios.post(`/api/supplier-order/${orderId}/supplier-link/`);
        if (orderId !== this.selectedId || this.supplierLinksDisabled) return;
        const link = `${(import.meta.env.VITE_PUBLIC_APP_URL || window.location.origin).replace(/\/$/, '')}/supplier-upload#${data.fragment}`;
        const copied = await this.copyText(link);
        this.showSaveToast(this.$t(copied ? 'Link copied.' : 'Unable to copy link. Allow clipboard access and try again.'), !copied);
      } catch {
        this.showSaveToast(this.$t('Unable to create supplier link. Check the order status.'), true);
      } finally { this.isCopyingSupplierLink = false; }
    },
    onLinksMenuFocusOut(event) {
      if (!event.currentTarget.contains(event.relatedTarget)) this.linksMenuOpen = false;
    },
    async sendToSupplier() {
      if (!this.isEdit || !this.orderItems.length || this.hasUnsavedChanges) return;
    if (!await askAction('Send order to supplier?')) return;
    this.isSending = true;
    try {
      const { data } = await axios.post(`/api/supplier-order/${this.selectedId}/send/`);
      this.orderForm.sent_at = data.sent_at || new Date().toISOString();
      clearCacheByPrefix('supplier-orders:');
      this.updateSavedSnapshot();
      this.showSaveToast('Order sent');
    } catch (e) {
      console.error(e);
      showNotice('Unable to send order.');
    } finally {
      this.isSending = false;
    }
  },
    openProductModalForEdit(product) {
      this.editingProduct = product;
      this.addProductToOrderAfterSave = false;
      this.showProductModal = true;
    },
    openProductModalWithName() {
      this.editingProduct = {name: this.positionSearch};
      this.addProductToOrderAfterSave = true;
      this.showProductModal = true;
    },
    openCounterpartyModal(role) {
      this.counterpartyModalRole = role;
      this.showCounterpartyModal = true;
    },
    onCounterpartySaved(counterparty) {
      if (counterparty.is_supplier && !this.suppliers.some(item => item.id === counterparty.id)) {
        this.suppliers.push(counterparty);
      }
      if (counterparty.is_customer && !this.customers.some(item => item.id === counterparty.id)) {
        this.customers.push(counterparty);
      }
      if (this.counterpartyModalRole === 'supplier' && counterparty.is_supplier) {
        this.orderForm.supplier_id = counterparty.id;
      }
      if (this.counterpartyModalRole === 'customer' && counterparty.is_customer) {
        this.orderForm.customer_id = counterparty.id;
      }
      this.showCounterpartyModal = false;
    },
    // 1) подсказки
    async fetchProductSuggestions() {
      if (this.positionSearch.length < 1) {
        this.productSuggestions = []
        return
      }
      const {data} = await axios.get('/api/products/', {
        params: {search: this.positionSearch}
      })
      this.productSuggestions = Array.isArray(data) ? data : (data.results || [])
    },

    // 2) добавить позицию
    async addPosition(product) {
      if (!this.orderForm.supplier_id && product.supplier?.id) {
        this.orderForm.supplier_id = product.supplier.id;
      }
      this.orderItems.push({
        id: `tmp-${Date.now()}-${product.id}`,
        product,
        quantity: 1,
        defective_quantity: 0,
        unit_price_cny: this.orderPurchasePrice(product),
        comment: '',
      });
      this.positionSearch = ''
      this.productSuggestions = []
    },

    // 3) удалить
    async removeItem(itemId) {
      if (!await confirmDelete('Remove this position from the order?')) return;
      this.orderItems = this.orderItems.filter(item => item.id !== itemId);
    },

    // 4) загрузить список
    async fetchOrderItems() {
      if (!this.selectedId) return;
      const {data} = await axios.get('/api/supplier-order-items/', {
        params: {order: this.selectedId}
      })
      this.orderItems = data.map(this.normalizeOrderItem)
    },

    async fetchRelatedDocuments() {
      if (this.isSamples) return;
      if (!this.selectedId) return;
      const {data} = await axios.get(`/api/supplier-order/${this.selectedId}/related-documents/`);
      this.relatedRoot = data.root;
      this.relatedDocs = data.children || [];
    },

    // 5) менять количество «на лету»
    async unusedEnsureOrderSaved(product = null) {
      if (this.selectedId) return true;

      if (!this.orderForm.supplier_id && product?.supplier?.id) {
        this.orderForm.supplier_id = product.supplier.id;
      }
      if (!this.orderForm.supplier_id) {
        showNotice('Select supplier before adding positions.');
        return false;
      }

      const fd = new FormData();
        if (!this.isEdit) fd.append('is_sample', this.isSamples ? 'true' : 'false');
      const allowed = [
        'responsible_id', 'trip_name', 'status_id', 'supplier_id', 'customer_id',
        'planned_receipt_date', 'shipment_date', 'china_exit_date', 'delivery_date',
        'shipping_address', 'shipping_code', 'supplier_comment', 'internal_comment', 'amount_cny', 'prepayment_amount_cny',
        'track_number', 'production_due_date', 'payment_date', 'order_number',
      ];
      allowed.forEach(k => {
        const v = this.orderForm[k];
        if (v != null && v !== '') fd.append(k, v);
      });
      this.attachments.forEach(f => fd.append('attachments', f));

      try {
        const {data} = await axios.post('/api/supplier-order/', fd, {
          headers: {'Content-Type': 'multipart/form-data'},
        });
        this.selectedId = data.id;
        this.orderForm = {
          ...this.defaultForm,
          ...data,
          responsible_id: data.responsible?.id || '', status_id: data.status?.id,
          supplier_id: data.supplier?.id,
          customer_id: data.customer?.id,
        };
        this.attachments = [];
        await this.$router.replace(`${this.sectionPath}/${data.id}`);
        return true;
      } catch (e) {
        console.error('Save error', e.response?.data || e);
        showNotice('Unable to save order before adding positions.');
        return false;
      }
    },

    async updatePosition(item) {
      item.quantity = this.formatQuantityInput(item.quantity);
      item.defective_quantity = this.formatQuantityInput(item.defective_quantity);
      item.unit_price_cny = this.formatQuantityInput(item.unit_price_cny);
      if (item.defective_quantity > item.quantity) {
        item.defective_quantity = item.quantity;
      }
    },
    resetPurchasePrice(item) {
      item.unit_price_cny = this.orderPurchasePrice(item.product);
    },
    async onProductSaved(product) {
      this.showProductModal = false;
      this.positionSearch = '';
      this.productSuggestions = [];
      if (!this.addProductToOrderAfterSave) {
        this.orderItems = this.orderItems.map(item =>
          item.product?.id === product.id ? {...item, product} : item
        );
        this.addProductToOrderAfterSave = false;
        return;
      }
      this.addProductToOrderAfterSave = false;
      if (!this.selectedId) {
        if (!this.orderForm.supplier_id && product.supplier?.id) {
          this.orderForm.supplier_id = product.supplier.id;
        }
        this.orderItems.push({
          id: `tmp-${Date.now()}-${product.id}`,
          product,
          quantity: 1,
          defective_quantity: 0,
          unit_price_cny: this.orderPurchasePrice(product),
          comment: '',
        });
        return;
      }
      if (!this.orderForm.supplier_id && product.supplier?.id) {
        this.orderForm.supplier_id = product.supplier.id;
      }
      this.orderItems.push({
        id: `tmp-${Date.now()}-${product.id}`,
        product,
        quantity: 1,
        defective_quantity: 0,
        unit_price_cny: this.orderPurchasePrice(product),
        comment: '',
      });
    },
    onReferenceCreated({type, item}) {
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
    /* --- навигация --- */
    goBack() {
      this.leaveToOrders();
    },
    async leaveToOrders() {
      const query = this.selectedId ? {highlight: this.selectedId} : {};
      this.$router.push({path: this.sectionPath, query});
    },
    async confirmUnsavedChanges(saveOptions = {}) {
      if (!this.hasUnsavedChanges) return true;
      const choice = await chooseExit();
      if (choice === 'save') {
        const saved = await this.saveOrder({silent: true, ...saveOptions});
        return !!saved;
      }
      return choice === 'discard';
    },
    showSaveToast(message, isError = false) {
      this.saveToast = message;
      this.saveToastError = isError;
      if (this.saveToastTimer) clearTimeout(this.saveToastTimer);
      this.saveToastTimer = setTimeout(() => {
        this.saveToast = '';
        this.saveToastTimer = null;
      }, 1800);
    },

    /* --- util --- */
    resetForm() {
      this.orderForm = {...this.defaultForm};
      if (!this.isEdit) this.setInitialStatus();
      this.orderItems = [];
      this.relatedRoot = null;
      this.relatedDocs = [];
    },
    setInitialStatus() {
      if (this.orderForm.status_id) return;
      const available=this.statuses.filter(status=>!status.is_retired);
      const initial = available.find(status => status.code === 'awaiting_proforma')
        || available.find(status => status.code === 'new') || available[0];
      if (initial) this.orderForm.status_id = initial.id;
    },
    currentSnapshot() {
      return JSON.stringify({
        order: {
          trip_name: this.orderForm.trip_name || '',
          responsible_id: this.orderForm.responsible_id || '',
          status_id: this.orderForm.status_id || '',
          supplier_id: this.orderForm.supplier_id || '',
          customer_id: this.orderForm.customer_id || '',
          planned_receipt_date: this.orderForm.planned_receipt_date || '',
          shipment_date: this.orderForm.shipment_date || '',
          china_exit_date: this.orderForm.china_exit_date || '',
          delivery_date: this.orderForm.delivery_date || '',
          shipping_address: this.orderForm.shipping_address || '',
          shipping_code: this.orderForm.shipping_code || '',
          supplier_comment: this.orderForm.supplier_comment || '',
          internal_comment: this.orderForm.internal_comment || '',
          amount_cny: this.orderForm.amount_cny || '',
          prepayment_amount_cny: this.orderForm.prepayment_amount_cny || '',
          track_number: this.orderForm.track_number || '',
          production_due_date: this.orderForm.production_due_date || '',
          payment_date: this.orderForm.payment_date || '',
        },
        items: this.orderItems.map(item => ({
          id: item.id,
          product_id: item.product?.id,
          quantity: this.numberOrZero(item.quantity),
          defective_quantity: this.numberOrZero(item.defective_quantity),
          unit_price_cny: this.numberOrZero(item.unit_price_cny),
          comment: item.comment || '',
        })),
        attachments: this.attachments.map(file => file.name),
      });
    },
    updateSavedSnapshot() {
      this.savedSnapshot = this.currentSnapshot();
      this.savedItemIds = this.orderItems
        .filter(item => !String(item.id).startsWith('tmp-'))
        .map(item => item.id);
    },
    numberOrZero(value) {
      const numberValue = Number(String(value ?? 0).replace(',', '.'));
      return Number.isFinite(numberValue) ? numberValue : 0;
    },
    formatQuantityInput(value) {
      return this.numberOrZero(value);
    },
    formatPrice(value) {
      const numberValue = this.numberOrZero(value);
      return numberValue ? numberValue.toLocaleString('ru-RU', { maximumFractionDigits: 2 }) : '—';
    },
    normalizeOrderItem(item) {
      return {
        ...item,
        quantity: this.formatQuantityInput(item.quantity),
        defective_quantity: this.formatQuantityInput(item.defective_quantity),
        unit_price_cny: this.numberOrZero(item.unit_price_cny ?? item.product?.purchase_price),
      };
    },
    formatDate(v) {
      return v ? new Date(v).toLocaleString() : '—';
    },

    /* --- справочники --- */
    async fetchAux() {
      try {
        const [
          supplierRes,
          customerRes,
          stRes,
          catRes,
          unitRes
        ] = await Promise.all([
          axios.get('/api/counterparties/options/', { params: { role: 'supplier' } }),
          axios.get('/api/counterparties/options/', { params: { role: 'customer' } }),
          axios.get('/api/supplier-order-statuses/', {params:{include_retired:'1'}}),
          axios.get('/api/product-category/'),
          axios.get('/api/units/'),
        ]);

        this.suppliers = supplierRes.data;
        this.customers = customerRes.data;
        this.statuses = stRes.data;
        if (!this.isEdit) this.setInitialStatus();
        this.categories = catRes.data;
        this.units = unitRes.data;
        await this.fetchDefaultSupplierShippingAddress();
        if (!this.isEdit && !this.orderForm.shipping_address && this.defaultSupplierShippingAddress) {
          this.orderForm.shipping_address = this.defaultSupplierShippingAddress;
        }
      } catch (e) {
        console.error(e);
        showNotice('Unable to load reference data.');
      }
    },

    async fetchDefaultSupplierShippingAddress() {
      const {data} = await axios.get('/api/settings/');
      const settings = Array.isArray(data) ? data[0] : data;
      this.defaultSupplierShippingAddress = settings?.company_china_warehouse_address || '';
      this.purchaseCnyRate = Number(settings?.cny_to_local_rate || 1);
      if (this.canEditPurchasePrice && this.canViewPurchasePrice) {
        const {data: defaults} = await axios.get('/api/supplier-order/purchase-defaults/');
        this.purchaseCnyRate = Number(defaults.cny_to_local_rate);
      }
    },

    /* --- загрузка/сохранение заказа --- */
    async refreshSupplierFiles() {
      try {
        const orderId = this.selectedId;
        const { data } = await axios.get(`/api/supplier-order/${orderId}/`);
        if (orderId !== this.selectedId) return;
        this.existingAttachments = data.attachments || [];
        const saved = JSON.parse(this.savedSnapshot || '{}');
        if (!saved.order) return;
        const incoming = {...data, status_id:data.status?.id};
        for (const field of ['amount_cny', 'track_number', 'shipment_date', 'status_id', 'payment_date', 'prepayment_amount_cny', 'prepayment_date']) {
          if (String(this.orderForm[field] || '') === String(saved.order[field] || '')) {
            this.orderForm[field] = incoming[field] ?? '';
            saved.order[field] = incoming[field] || '';
          }
        }
        this.orderForm.field_sources = data.field_sources || {};
        this.orderForm.payment_state = data.payment_state || null;
        this.orderForm.payment_plan = data.payment_plan || null;
        this.orderForm.updated_at = data.updated_at;
        this.orderForm.updated_by = data.updated_by;
        this.savedSnapshot = JSON.stringify(saved);
      } catch { /* Keep the current form and file list on a temporary network failure. */ }
    },
    async fetchOrder() {
      try {
        const r = await axios.get(`/api/supplier-order/${this.selectedId}/`);
        const o = r.data;
        this.orderForm = {
          ...this.defaultForm, ...o,
          responsible_id: o.responsible?.id || '', status_id: o.status?.id, supplier_id: o.supplier?.id, customer_id: o.customer?.id
        };
        this.paymentPurpose = o.payment_plan?.active_purpose === 'balance' ? 'balance' : 'prepayment';
        this.existingAttachments = o.attachments || [];
        this.qrPreview = o.payment_details_qr;
      } catch (e) {
        console.error(e);
        showNotice('Unable to load order.');
      }
    },

    async saveBeforeDeposit() {
      const saved = await this.saveOrder({silent: true, skipRedirect: true});
      await this.$nextTick();
      return saved;
    },
    async saveOrder(options = {}) {
      const silent = options?.silent === true;
      const skipRedirect = options?.skipRedirect === true;
      if (this.isEdit && !this.hasUnsavedChanges) {
        if (!silent) this.showSaveToast('No changes to save');
        return this.orderForm;
      }
      this.isSaving = true;
      if (!this.canManageOrders) {
        try {
          await axios.patch(`/api/supplier-order/${this.selectedId}/`, {
            delivery_date:this.orderForm.delivery_date || null, status_id:this.orderForm.status_id,
            items:this.orderItems.map(item=>({id:item.id,defective_quantity:item.defective_quantity || 0})),
          });
          await Promise.all([this.fetchOrder(),this.fetchOrderItems()]);
          this.updateSavedSnapshot();
          clearCacheByPrefix('supplier-orders:');
          window.dispatchEvent(new Event('warehouse-stock-changed'));
          if (!silent) this.showSaveToast(this.$t('Order saved'));
          return this.orderForm;
        } catch(error) {
          this.showSaveToast(this.$t(error.response?.data?.detail || 'Unable to save warehouse changes.'),true);
        } finally { this.isSaving=false; }
        return;
      }
      const pendingItems = this.selectedId ? [] : [...this.orderItems];
      try {
        /* 1. собираем form-data */
        const fd = new FormData();
        if (!this.isEdit) fd.append('is_sample', this.isSamples ? 'true' : 'false');
        const allowed = [
          'responsible_id', 'trip_name', 'status_id', 'supplier_id', 'customer_id',
          'planned_receipt_date', 'shipment_date', 'china_exit_date', 'delivery_date',
          'shipping_address', 'shipping_code', 'supplier_comment', 'internal_comment', 'amount_cny', 'prepayment_amount_cny',
          'track_number', 'production_due_date', 'payment_date', 'order_number',
        ];
        allowed.forEach(k => {
          if (['amount_cny', 'prepayment_amount_cny'].includes(k) && !this.canEditPurchasePrice) return;
          const v = this.orderForm[k];
          if (this.isEdit && ['track_number', 'shipment_date', 'amount_cny', 'prepayment_amount_cny'].includes(k)) {
            const saved = JSON.parse(this.savedSnapshot || '{}').order || {};
            if (String(v || '') === String(saved[k] || '')) return;
          }
          if (v != null && (v !== '' || ['trip_name', 'shipping_address', 'supplier_comment', 'internal_comment', 'prepayment_amount_cny', 'track_number', 'shipment_date', 'planned_receipt_date', 'production_due_date'].includes(k))) fd.append(k, v);
        });

        /* QR */
        if (this.orderForm.payment_details_qr instanceof File)
          fd.append('payment_details_qr', this.orderForm.payment_details_qr);

        /* новые вложения */
        this.attachments.forEach(f => fd.append('attachments', f));

        const cfg = {headers: {'Content-Type': 'multipart/form-data'}};
        let res;

        if (this.isEdit) {
          /* PATCH */
          res = await axios.patch(`/api/supplier-order/${this.selectedId}/`, fd, cfg);
          const currentExistingIds = this.orderItems
            .filter(item => !String(item.id).startsWith('tmp-'))
            .map(item => item.id);
          const removedIds = this.savedItemIds.filter(id => !currentExistingIds.includes(id));
          for (const itemId of removedIds) {
            await axios.delete(`/api/supplier-order-items/${itemId}/`);
          }
          for (const item of this.orderItems) {
            if (String(item.id).startsWith('tmp-')) {
              await axios.post('/api/supplier-order-items/', {
                order: this.selectedId,
                product_id: item.product.id,
                quantity: item.quantity,
                defective_quantity: item.defective_quantity || 0,
                unit_price_cny: item.unit_price_cny,
                comment: item.comment || '',
              });
            } else {
              await axios.patch(`/api/supplier-order-items/${item.id}/`, {
                quantity: item.quantity,
                defective_quantity: item.defective_quantity || 0,
                unit_price_cny: item.unit_price_cny,
                comment: item.comment || '',
              });
            }
          }
          await this.fetchOrderItems();
          this.orderForm = {...this.orderForm, ...res.data};
          if (!silent) this.showSaveToast('Order saved');
        } else {
          /* POST → переводим страницу в режим редактирования созданного заказа */
          res = await axios.post('/api/supplier-order/', fd, cfg);
          const newOrderId = res.data.id;
          for (const item of pendingItems) {
            await axios.post('/api/supplier-order-items/', {
              order: newOrderId,
              product_id: item.product.id,
              quantity: item.quantity,
              defective_quantity: item.defective_quantity || 0,
              unit_price_cny: item.unit_price_cny,
              comment: item.comment || '',
            });
          }
          this.selectedId = newOrderId;
          this.orderForm = {
            ...this.defaultForm,
            ...res.data,
            responsible_id: res.data.responsible?.id || '', status_id: res.data.status?.id,
            supplier_id: res.data.supplier?.id,
            customer_id: res.data.customer?.id,
          };
          if (!silent) this.showSaveToast('Order created');
          if (!skipRedirect) {
            this.suppressLeaveGuard = true;
            await this.$router.replace(`${this.sectionPath}/${res.data.id}`);
            this.suppressLeaveGuard = false;
          }
          await this.fetchOrderItems();
          this.attachments = [];
        clearCacheByPrefix('supplier-orders:');
        this.updateSavedSnapshot();
          return res.data;
          return;                /* компонент перезагрузится watcher-ом */
        }

        /* очищаем буферы */
        this.attachments = [];
        clearCacheByPrefix('supplier-orders:');
        this.updateSavedSnapshot();
        return res.data;

      } catch (e) {
        console.error('Save error', e.response?.data || e);
        showNotice('Unable to save order. Please check the fields.');
      } finally {
        this.isSaving = false;
      }
    },

    /* --- вложения --- */
    async deleteAttachment(id) {
      if (!await confirmDelete('Delete this file?')) return;
      try {
        await axios.delete(`/api/supplier-order/${this.selectedId}/attachments/${id}/`);
        this.existingAttachments = this.existingAttachments.filter(a => a.id !== id);
      } catch (e) {
        console.error(e);
        showNotice('Unable to delete file.');
      }
    },

    /* --- история изменений --- */
    async openHistory() {
      if (!this.selectedId) return;
      this.showEditContent = false;
      this.showHistoryContent = false;
      try {
        this.historyLogs = (await axios.get(`/api/supplier-order/${this.selectedId}/history/`)).data;
      } finally {
        this.showHistoryContent = true;
        this.showHistoryModal = true;
      }
    },
    closeHistory() {
      this.showHistoryModal = false;
      this.showHistoryContent = false;
      this.showEditContent = true;
    },

    /* --- отображение полей в истории --- */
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

    fieldLabel(k) {
      const m = {
        trip_name: 'Trip / exhibition / meeting', is_sample: 'Samples and trips', order_number: 'Order#', supplier_id: 'Supplier', customer_id: 'Customer',
        planned_receipt_date: 'Plan Receipt', shipment_date: 'Shipment',
        delivery_date: 'Delivery', amount_cny: 'Amount', prepayment_amount_cny: 'Prepayment', prepayment_date: 'Prepayment date', track_number: 'Tracking number (within China)',
        item_unit_price_cny: 'Item purchase price',
        logistic_invoice_no: 'Logistic Invoice#', china_exit_date: 'China Exit',
        responsible: 'Responsible', production_due_date: 'Production Due', payment_date: 'Payment Date',
        payment_details_qr: 'Payment QR', shipping_address: 'Address',
        shipping_code: 'Shipping Code (Logistics Code)', supplier_comment: 'Comment to supplier',
        internal_comment: 'Order comment', status_id: 'Status', logistics_document: 'Logistics document',
        item_defective_quantity: 'Defective quantity', item_receipt_comment: 'Receipt note', has_defects: 'Has defects'
      };
      return this.$t(m[k] || { deposit_applied: 'Deposit applied', deposit_refunded: 'Deposit returned', attachment: 'Attachment', is_archived: 'Archived', supplier_submission: 'Supplier submission', payment_receipt: 'Payment receipt' }[k] || k);
    },
    formatValue(field, val) {
      if (field === 'payment_receipt') return val || '—';
      if (field === 'supplier_submission') return val ? this.$t('Received from supplier') : '—';
      if (field === 'status_id') {
        const s = this.statuses.find(x => String(x.id) === String(val));
        return this.$auditDirectory(s, 'supplierOrderStatus');
      }
      if (field === 'payment_details_qr')
        return val ? val.split('/').pop() : '—';
      return this.$auditBoolean(field, val);
    },

    /* --- QR-код --- */
    attachmentName(att) {
      if (att.file_name) return att.file_name;
      const rawName = att.file ? att.file.split('/').pop() : '';
      try {
        return decodeURIComponent(rawName);
      } catch {
        return rawName;
      }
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

    showQr(url) {
      this.qrModalUrl = url;
      this.showQrContent = true;
    },
  }
};
</script>

<style scoped>
/* базовые эффекты модальных окон и списков вложений */
/* (скопированы из исходного файла без изменений) */
.modal-backdrop {
  display: none;
}

.modal-backdrop.show {
  display: block;
}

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
  opacity: 0;
  transform: translateY(-10px);
}

.history-modal-body {
  max-height: calc(100vh - 220px);
  overflow-y: auto;
}

.attachment-list {
  list-style: none;
  padding-left: 0;
}

.attachment-list li {
  margin-bottom: .25rem;
}

.attachment-list a {
  display: inline-block;
  max-width: 100%;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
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
.sample-form > .row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.65rem;
  margin: 0;
  max-width: 900px;
}
.order-form-grid.sample-form > .row > div[class*="col-"] {
  width: 100%;
  max-width: none;
  margin: 0;
  padding: 0;
}
.sample-form > .row > .col-12 {
  grid-column: 1 / -1;
}
.sample-form .sample-comment { order: 1; }
.sample-form .payment-qr-col { order: 2; }
.sample-form .qr-preview-box { width: 120px; height: 120px; padding: 8px; }
@media (max-width: 575.98px) {
  .sample-form > .row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

.compact-text-field {
  max-width: 760px;
}
.compact-files-block {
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
.order-form-grid [class*="col-"]:not(.col-12):not(.col-6) {
  flex: 0 0 auto;
  width: min(100%, 250px);
}
.order-form-grid .col-6:not(.payment-qr-col) {
  flex: 0 0 auto;
  width: min(100%, 250px);
}
.order-form-grid .col-12 textarea {
  width: 100%;
}
.qr-preview-box,
.qr-modal-frame {
  display: flex;
  align-items: center;
  justify-content: center;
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
  margin: 0 auto;
  padding: 14px;
}
.product-link {
  color: #0d6efd;
  cursor: pointer;
}
.product-link:hover {
  color: #0a58ca;
  text-decoration: underline;
}
.positions-table-wrap {
  max-width: 760px;
  overflow-x: auto;
}
.positions-table {
  table-layout: fixed;
  min-width: 560px;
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
.supplier-positions-table {
  width: auto;
}
.unit-col {
  width: 78px;
}
.qty-col {
  width: 86px;
}
.qty-input {
  width: 64px;
  text-align: center;
}
.money-col {
  width: 120px;
}
.action-col {
  width: 48px;
  text-align: center;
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
