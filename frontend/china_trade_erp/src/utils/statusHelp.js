// System codes remain unchanged when a company edits a status name or color.
const supplier = {
  awaiting_proforma: ["Ждём проформу", "Awaiting proforma", "Начальный статус сохранённого заказа; проформа по ссылке переводит его в «Проформа от фабрики».", "Initial saved order status; a proforma uploaded through the link moves it to Proforma from factory."],
  proforma_received: ["Проформа от фабрики", "Proforma from factory", "По ссылке статус меняется после загрузки счёта; при обычном вложении выберите его вручную. Проверьте счёт перед переводом заказа на оплату.", "The link changes this status after an invoice upload; an ordinary attachment requires a manual status change. Check the invoice before moving the order to payment."],
  payment_pending: ["Заказ на оплате", "Payment pending", "Выбирается вручную после проверки счёта. Следующий этап зависит от предоплаты или полной оплаты по ссылке либо зачёта депозита.", "Select manually after checking the invoice. The next stage depends on an advance or full payment through the link, or deposit allocation."],
  in_production: ["В производстве", "In production", "Чек аванса по платёжной ссылке или полный зачёт аванса депозитом переводит заказ в производство. Обычное вложение чека статус не меняет.", "An advance receipt through the payment link or full advance coverage by deposit moves the order to production. An ordinary receipt attachment does not change the status."],
  awaiting_shipment: ["Отправлен на отгрузку", "Awaiting shipment", "Чек полной оплаты или остатка по ссылке либо полный зачёт этапа депозитом переводит заказ на отгрузку. Запись в системе не проверяет банковский перевод.", "A full or balance receipt through the link, or full deposit coverage of that stage, moves the order to awaiting shipment. The system does not verify the bank transfer."],
  shipped: ["Отгружен", "Shipped", "По ссылке меняется после подтверждения отправки всего заказа с треками и датой. Частичная отправка статус не меняет; данные и статус можно указать вручную.", "Through the link, changes after a full shipment is confirmed with tracking and a date. A partial shipment leaves the status unchanged; details and status can also be entered manually."],
  departed_china: ["Вышел из Китая", "Departed from China", "Автоматически устанавливается после подтверждения всех треков логистами, если фабрика не ожидает отправки остатка. Логистическая ссылка также рассчитывает плановое поступление.", "Set automatically once logistics confirms all tracking and the factory has no remaining shipment. The logistics link also calculates planned receipt."],
  received: ["Получен", "Received", "При закупке на склад годный товар попадает в остаток, брак учитывается отдельно. Закупка под покупателя не пополняет свободный склад; при приёмке нужна дата.", "For warehouse purchases, usable goods enter stock and defects are separate. Purchases for a customer do not replenish free stock; receipt requires a date."],
  cancelled: ["Отменён", "Cancelled", "Убирает ожидаемое поступление и закрывает ссылки поставщика и оплаты. Возврат денег или использованного депозита оформляется отдельно.", "Removes expected stock and closes supplier and payment links. Refund money or return the applied deposit separately."],
}
const customer = {
  new: ["Новый", "New", "Складские позиции резервируются, кроме товаров, закупаемых под этот заказ.", "Warehouse products are reserved, except goods purchased specifically for this order."],
  in_progress: ["В работе", "In progress", "Обычные складские позиции остаются в резерве; оплата учитывается отдельно.", "Ordinary warehouse products remain reserved; payments are tracked separately."],
  shipped: ["Отгружен", "Shipped", "Обычные складские позиции переходят из резерва в отгрузку. Товары из связанных закупок обрабатываются отдельно.", "Ordinary warehouse products move from reservation to shipment. Linked purchase products are handled separately."],
  completed: ["Завершён", "Completed", "Обычные складские позиции учитываются как отгруженные; повторное сохранение не списывает их снова. Оплата учитывается отдельно.", "Ordinary warehouse products count as shipped; saving again does not deduct them twice. Payments are tracked separately."],
  cancelled: ['Отменён', 'Cancelled', 'Заказ отменён, складской резерв снимается. Оплаты и депозит не возвращаются автоматически — оформите расчёты отдельно.', 'Order cancelled and stock reservations removed. Payments and deposits are not refunded automatically; settle them separately.'],
}
const counterparty = {
  new: ['Новый', 'New', 'Метка нового контрагента. Сама по себе не меняет заказы, оплаты или склад.', 'Label for a new counterparty. Does not itself change orders, payments or stock.'],
  active: ['Активный', 'Active', 'Метка действующего контрагента. Не меняет суммы, склад или права сотрудников.', 'Label for an active counterparty. Does not change amounts, stock or employee permissions.'],
  blocked: ['Заблокирован', 'Blocked', 'Метка контрагента. Не отменяет его заказы и оплаты автоматически и сама по себе не является блокировкой доступа.', 'Counterparty label. Does not automatically cancel orders or payments and is not itself an access block.'],
}
export function systemStatusHelp(status, kind) {
  if (!status?.is_system || !status.code) return null
  const row = ({ supplier, customer, counterparty })[kind]?.[status.code]
  if (!row) return null
  return { title: `Системный статус: ${row[0]}`, titleEn: `System status: ${row[1]}`, body: `${row[2]} Название и цвет можно менять; это назначение сохраняется.`, bodyEn: `${row[3]} Renaming or recoloring keeps this behavior.` }
}
