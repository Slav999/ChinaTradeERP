import { reactive } from 'vue'
import { translateChatText } from './utils/chatTranslations.js'

const ru = {
  'Add translation': 'Добавить перевод',
  'Edit translation': 'Изменить перевод',
  'Optional': 'Необязательно',
  'Your company bank details': 'Банковские реквизиты вашей компании',
  'Use your company rates and delivery tariff. These settings update automatic product prices.': 'Укажите свои курсы и тариф доставки. Эти настройки обновляют автоматические цены товаров.',
  'Logo for order PDFs; China warehouse address for supplier orders.': 'Логотип — для PDF заказов. Адрес склада в Китае — для заказов поставщику.',
  'Delivery days and shipment history help forecast stock. Set the minimum and batch size on each product.': 'Срок доставки и история отгрузок — для прогноза остатков. Минимум и партия задаются в товаре.',
  'Full company access': 'Полный доступ к компании, включая сотрудников, настройки и финансовые данные.',
  'Supplier orders and products': 'Управление заказами поставщикам и товарами. Доступ к закупочным ценам и себестоимости.',
  'Customer orders and counterparties': 'Управление заказами клиентов и контрагентами. Доступ к продажным ценам и скидкам в заказах.',
  'Read-only financial analytics and reports': 'Просмотр заказов, закупочных и продажных цен, себестоимости и финансовых отчётов без редактирования.',
  'Warehouse stock and operational order access': 'Управление складом и приёмка заказов поставщиков. Без доступа к ценам.',
  'Read-only access': 'Просмотр заказов, товаров, контрагентов и склада без редактирования и доступа к ценам.',
  'Fully compensated': 'Полностью компенсирован',
  'For defective goods, use compensation to reduce the order value along with the refund.': 'При браке используйте компенсацию: она уменьшит стоимость заказа вместе с возвратом денег.',
  'Defect compensation': 'Компенсация за брак',
  'Compensation to deposit': 'Компенсация на депозит',
  'Cash compensation': 'Компенсация наличными',
  'Bank compensation': 'Компенсация переводом',
  'Compensations': 'Компенсации',
  'Original order total': 'Исходная сумма заказа',
  'After compensation': 'С учётом компенсаций',
  'Reduces the order value and records a refund or deposit credit without creating a new debt.': 'Уменьшает стоимость заказа и фиксирует возврат денег или зачисление на депозит без нового долга.',
  'Compensation cannot exceed the paid amount or the remaining order value.': 'Компенсация не может превышать оплаченную сумму или стоимость заказа с учётом прежних компенсаций.',
  'Choose cash or bank transfer.': 'Выберите наличные или банковский перевод.',
  'Overpayment credited to deposit': 'Переплата зачислена на депозит',
  'Do not credit to deposit': 'Не зачислять на депозит',
  'Select an operation and specify a reversal reason.': 'Выберите операцию и укажите причину отмены.',
  'Specify a reason.': 'Укажите основание.',
  'Enter a reason for the deposit.': 'Укажите основание для внесения депозита.',
  'Enter a nonzero deposit amount.': 'Укажите ненулевую сумму депозита.',
  'Save the deposit entry before closing the card.': 'Сохраните запись депозита перед закрытием карточки.',
  'Wait for the current operation to finish.': 'Дождитесь завершения текущей операции.',
  'Deposit account': 'Тип депозита',
  "Order payment": "Оплата заказа",
  "Not paid": "Не оплачен",
  "Partially paid": "Частично оплачен",
  "Paid": "Оплачен",
  "Order total": "Сумма заказа",
  "Remaining to pay": "Остаток к оплате",
  "Overpayment": "Переплата",
  "Transfer to deposit": "Перенести на депозит",
  "Add payment": "Добавить оплату",
  "Use customer deposit": "Использовать депозит",
  "Record refund": "Оформить возврат",
  "Payment date": "Дата оплаты",
  "Payment method": "Способ оплаты",
  "Bank transfer": "Банковский перевод",
  "Cash": "Наличные",
  "Payment documents": "Документы оплаты",
  "No payment operations yet.": "Оплат пока нет.",
  "Cash payment": "Оплата наличными",
  "Bank payment": "Оплата переводом",
  "Customer deposit applied": "Зачёт депозита",
  "Refund": "Возврат денег",
  "Transferred to deposit": "Перенос на депозит",
  "Operation reversal": "Отмена операции",
  "Operation reversed": "Операция отменена",
  "Reverse operation": "Отменить операцию",
  "Return deposit": "Вернуть депозит",
  "Payment document": "Документ оплаты",
  "Sent commercial offer": "Отправленное предложение",
  "Commercial offer: delivery unconfirmed": "Предложение: отправка не подтверждена",
  "Order cancelled. Return the applied deposit or record a refund.": "Заказ отменён. Верните зачтённый депозит или оформите возврат.",
  "Order changes will be saved with this operation.": "Изменения заказа сохранятся вместе с операцией.",
  "Unable to save payment.": "Не удалось сохранить оплату.",
  "Unable to download document.": "Не удалось скачать документ.",
  "Work events and reminders": "Рабочие события и напоминания",
  "Show more": "Показать ещё",
  "The amount exceeds the deposit or order balance.": "Сумма превышает депозит или остаток к оплате.",
  "The amount exceeds the paid order amount.": "Сумма превышает оплаченную часть заказа.",
  "This operation cannot be reversed.": "Эту операцию нельзя отменить.",
  "Reverse related refunds or deposit transfers first.": "Сначала отмените связанные возвраты или переносы на депозит.",
  "The deposit has already been used. Return it first.": "Депозит уже использован. Сначала верните его.",
  "Return the deposit by reversing its original operation.": "Для возврата депозита отмените его зачёт.",
  "The order payment currency must match the company currency.": "Валюта оплат заказа должна совпадать с валютой компании.",
  "Restore the order before adding a payment.": "Восстановите заказ перед добавлением оплаты.",
  "Attach a bank payment document.": "Прикрепите документ банковского платежа.",
  "Upload up to 5 files, up to 5 MB each.": "Загрузите до 5 файлов, каждый до 5 МБ.",
  "Use PDF, PNG or JPEG, up to 5 MB.": "Используйте PDF, PNG или JPEG до 5 МБ.",
  "Unable to confirm email delivery. The PDF is saved in files; check delivery before sending again.": "Не удалось подтвердить отправку письма. PDF сохранён в файлах; перед повторной отправкой проверьте доставку.",
  "The customer cannot be changed after payment operations.": "После операций оплаты нельзя изменить покупателя.",
  "Orders with payment history cannot be deleted. Cancel the order instead.": "У заказа есть история оплат. Используйте отмену заказа вместо удаления.",
  "Payment documents and sent PDFs are retained in the order history.": "Документы оплаты и отправленные PDF сохраняются в истории заказа.",
  'Planned arrival': 'Плановое поступление',
  'Planned arrival from': 'Плановое поступление с', 'Planned arrival to': 'Плановое поступление по',
  'End date must not be earlier than start date.': 'Дата окончания не может быть раньше даты начала.',
  'Supplier receipt date': 'Приёмка связанных заказов поставщику',
  'Clear date filter': 'Убрать фильтр по дате',
  'Responsible': 'Ответственный', 'Search by name': 'Поиск по имени',
  'Unable to load employees.': 'Не удалось загрузить сотрудников.',
  'Balance to pay, CNY': 'Остаток к оплате, CNY',
  'Prepaid orders with balance due': 'Предоплата внесена · есть остаток',
  'Open details': 'Открыть детали',
  'Order': 'Заказ',
  'Select product': 'Выбрать товар',
  'Support': 'Поддержка',
  'Contact support': 'Обратиться в поддержку',
  'Support chat is coming soon. Messages cannot be sent yet.': 'Чат поддержки скоро появится. Отправка сообщений пока недоступна.',
  'Support messages will appear here': 'Здесь можно будет написать в поддержку',
  'Table columns': 'Колонки таблицы',
  'Drag column headers to reorder them': 'Перетаскивайте заголовки колонок, чтобы менять порядок',
  'Move column left': 'Переместить колонку влево',
  'Move column right': 'Переместить колонку вправо',
  'Reset columns': 'Вернуть исходные колонки',
  'Saving…': 'Сохранение…',
  'Saved in your profile': 'Сохранено в вашем профиле',
  'Unable to save table settings.': 'Не удалось сохранить настройки таблицы.',
  'Unable to load table settings.': 'Не удалось загрузить настройки таблицы.',
  'Select products': 'Выбор товаров',
  'Tracking number': 'Трек-номер',
  'Created at': 'Дата создания',
  'Sent at': 'Дата отправки письма',
  'Production deadline': 'Срок производства',

  'Delete this group for everyone?\nMembers will lose access to its messages and attachments.': 'Удалить группу для всех участников?\nУчастники потеряют доступ к сообщениям и вложениям этой группы.',
  'Delete this conversation for you?\nOther participants will keep their history.': 'Удалить переписку у вас?\nИстория у других участников сохранится.',
  'Remove this position from the order?': 'Удалить эту позицию из заказа?',
  'Confirm deletion': 'Подтверждение удаления',
  'Delete this document?': 'Удалить этот документ?',
  'Delete this record?': 'Удалить эту запись?',
  'Delete this message?': 'Удалить это сообщение?',
  'Start writing here…': 'Начните писать здесь…',
  'Notebook': 'Блокнот', 'Personal notebook': 'Личный блокнот',
  'Your notes': 'Ваши заметки',
  'Notes': 'Заметки', 'Reusable notes': 'Постоянные заметки',
  'Things to remember and follow up on': 'Дела, идеи и напоминания',
  'Frequently used text, ready to copy': 'Тексты, которые часто нужны в работе',
  'New note': 'Новая заметка', 'Edit note': 'Редактирование заметки', 'Add note': 'Добавить заметку',
  'Note section': 'Раздел блокнота', 'Title (optional)': 'Заголовок (необязательно)',
  'Note text': 'Текст заметки', 'Write a note or reusable text…': 'Запишите заметку или текст для копирования…',
  'Remind me': 'Напомнить', 'Reminder date and time': 'Дата и время напоминания', 'Your local time': 'Ваше местное время',
  'No notes yet.': 'Заметок пока нет.', 'Reopen note': 'Вернуть в работу', 'Done': 'Выполнено',
  'Delete note': 'Удалить заметку', 'Delete this note?': 'Удалить эту заметку?',
  'Discard unsaved note changes?': 'Отменить несохранённые изменения заметки?',
  'Unable to save or load notes.': 'Не удалось сохранить или загрузить заметки.',
  'Unable to copy text. Select and copy it manually.': 'Не удалось скопировать текст. Выделите его и скопируйте вручную.',
  'Enter note text.': 'Введите текст заметки.', 'Choose a future reminder time.': 'Выберите будущее время напоминания.',
  'Back to Orders': 'Назад к заказам',
  'Deposit:': 'Депозит:', 'Balance in previous currency:': 'Остаток в прежней валюте:',
  'Applied at this stage:': 'Зачтено в этом этапе:', 'Amount to transfer:': 'К переводу:',
  'Return': 'Вернуть', 'to deposit': 'на депозит', 'Retry sending': 'Повторить отправку',
  'Transaction history': 'История операций',
  'Reason: opening balance, top-up, compensation…': 'Основание: остаток, пополнение, компенсация…',
  'A positive amount tops up the deposit; a negative amount adjusts the balance.': 'Положительная сумма пополняет депозит, отрицательная — корректирует остаток.',
  'Apply payments in the supplier order.': 'Оплату заказа поставщику проводите в заказе.',
  'The supplier has been emailed about the deposit payment.': 'Поставщику отправлено письмо об оплате депозитом.',
  'Email queued for sending.': 'Письмо ожидает отправки.', 'Sending email…': 'Письмо отправляется…',
  'Unable to email the supplier.': 'Не удалось отправить письмо поставщику.',
  'Email delivery is unconfirmed. Check before retrying.': 'Доставка письма не подтверждена. Перед повтором проверьте отправку.',
  'Sending cancelled: order cancelled or deposit returned.': 'Отправка отменена: заказ отменён или депозит возвращён.',
  'Deposit': 'Депозит', 'Amount': 'Сумма', 'Counterparty documents': 'Документы контрагента',
  'No documents yet.': 'Документов пока нет.', 'Up to 5 MB': 'До 5 МБ',
  'Use deposit': 'Использовать депозит', 'Apply deposit': 'Зачесть депозит', 'Payment stage settled.': 'Этап оплачен.',
  'Save entry': 'Записать', 'Recorded by': 'Кто записал',
  'First save the counterparty, then add documents and deposits.': 'Сначала сохраните контрагента, затем добавьте документы и депозит.',
  'Order comment': 'Комментарий к заказу',
  'Supplier deposit': 'Депозит поставщика',
  'Customer deposit': 'Депозит покупателя',
  'Document added': 'Добавлен документ',
  'Document removed': 'Удалён документ',
  'Deposit applied': 'Зачтён депозит',
  'Deposit returned': 'Возврат депозита',
  'Prepayment CNY': 'Предоплата, CNY',
  'Prepayment date': 'Дата предоплаты',
  'Payment purpose': 'Назначение платежа',
  'Prepayment': 'Предоплата',
  'Final payment': 'Остаток к оплате',
  'Prepayment must not be negative.': 'Предоплата не может быть отрицательной.',
  'Prepayment must be less than the order total.': 'Предоплата должна быть меньше суммы заказа.',
  'Prepayment cannot be changed after payment receipts were uploaded.': 'Нельзя изменить предоплату после загрузки чеков.',
  'Upload the prepayment receipt before preparing the final payment.': 'Сначала загрузите чек предоплаты.',
  'The supplier changed after prepayment. Review the payment.': 'После предоплаты изменился поставщик. Проверьте оплату.',
  'No final payment is due. Review the order total.': 'Остатка к оплате нет. Проверьте сумму заказа.',

  'Unable to save warehouse changes.': 'Не удалось сохранить данные приёмки.',
  'Enter a receipt date and add order items before marking Received.': 'Укажите дату получения и позиции заказа перед выбором «Получен».',
  'Defective quantity cannot exceed ordered quantity.': 'Количество брака не может превышать заказанное количество.',
  'Selected order items are unavailable.': 'Позиции заказа изменились. Обновите страницу.',
  'Receive supplier orders': 'Принимать заказы поставщиков',
  'Receipt and defects': 'Приёмка и брак',
  'Has defects': 'Есть брак',
  'Receipt date': 'Дата приёмки',
  'Ordered': 'Заказано',
  'Received quantity': 'Получено',
  'Defective quantity': 'Брак',
  'Receipt note': 'Примечание при приёмке',
  'Receipt note: damage, packaging, inspection': 'Примечание: повреждения, упаковка, результат проверки',
  'Confirm receipt only when the entire order has arrived. If quantities differ, contact the purchasing manager.': 'Подтверждайте приёмку, когда поступил весь заказ. Если количество отличается, сообщите менеджеру ВЭД.',
  'I checked the quantities and condition of the goods.': 'Количество и состояние товара проверены.',
  'Confirm receipt': 'Подтвердить приёмку',
  'Receipt saved.': 'Приёмка сохранена.',
  'Received quantity must match the order quantity before confirming receipt.': 'Для полной приёмки должно поступить всё заказанное количество. Если есть расхождения, сообщите менеджеру ВЭД.',
  'Receipt date cannot be in the future.': 'Дата приёмки не может быть в будущем.',
  'All order items must be checked.': 'Нужно проверить все позиции заказа.',
  'Cancelled or closed orders cannot be received.': 'Отменённый или закрытый заказ нельзя принять.',
  'The received status is not configured.': 'Статус «Получен» не настроен.',
  'Unable to confirm receipt. Check quantities and date.': 'Не удалось подтвердить приёмку. Проверьте количество и дату.',
  'Awaiting proforma': 'Ждём проформу',
  'Proforma from factory': 'Проформа от фабрики',
  'Payment pending': 'Заказ на оплате',
  'directory.supplierOrderStatus.Awaiting proforma': 'Ждём проформу',
  'directory.supplierOrderStatus.Proforma from factory': 'Проформа от фабрики',
  'directory.supplierOrderStatus.Payment pending': 'Заказ на оплате',
  'Logistics link': 'Ссылка логистам',
  'Uploaded by logistics': 'Загружено логистами',
  'Via logistics link': 'По ссылке логистам',
  'Logistics document': 'Документ логистов',
  'Unable to create logistics link.': 'Не удалось создать ссылку логистам.',
  'Download document': 'Скачать документ',
  'Copy waybill number': 'Копировать номер',
  'Copied': 'Скопировано',
  'Unable to copy number.': 'Не удалось скопировать номер.',
  'directory.supplierOrderStatus.Shipped': 'Отгружен',
  'directory.supplierOrderStatus.Departed from China': 'Вышел из Китая',
  'Departed from China': 'Вышел из Китая',
  'Production and delivery': 'Производство и доставка',
  'Shipping Code (Logistics Code)': 'Код поставки (код логистов)',
  'Tracking number (within China)': 'Трек-номер (по Китаю)',
  'Updated from linked supplier orders.': 'Обновляется из связанных заказов поставщикам.',
  'The order supplier has changed. Review the payment before resending.': 'Поставщик заказа изменился. Проверьте оплату перед повторной отправкой письма.',
  'Via payment link': 'По ссылке для оплаты',
  "This comment is included in the PDF sent to the supplier.": "Этот комментарий попадёт в PDF заказа, отправляемый поставщику.",
  "This comment is included in the PDF sent to the customer.": "Этот комментарий попадёт в PDF, отправляемый покупателю.",
  "Payment link": "Ссылка для оплаты",
  "Payment card PNG": "Карточка оплаты PNG",
  "Payment receipt": "Чек оплаты",
  "Awaiting shipment": "Отправлен на отгрузку",
  "directory.supplierOrderStatus.Awaiting shipment": "Отправлен на отгрузку",
  "Payment receipt saved. The supplier email has not been confirmed as sent.": "Чек сохранён. Отправка письма поставщику пока не подтверждена.",
  "Retry email": "Повторить отправку письма",
  "Payment email sent.": "Письмо поставщику отправлено.",
  "Payment email could not be sent.": "Не удалось отправить письмо поставщику.",
  "Check whether the supplier already received the email. Send it again?": "Проверьте, не получил ли поставщик письмо. Отправить его повторно?",
  "Unable to prepare payment.": "Не удалось подготовить оплату.",
  "Payment access is unavailable for this order status.": "Для этого статуса заказа ссылка для оплаты недоступна.",
  "Payment confirmation has already been received for this order.": "Чек оплаты этого заказа уже получен.",
  "Enter a positive order amount before preparing payment.": "Укажите сумму заказа больше нуля перед подготовкой оплаты.",
  "Set the supplier email before preparing payment.": "Укажите почту поставщика перед подготовкой оплаты.",
  "Set a valid supplier email before preparing payment.": "Укажите корректную почту поставщика перед подготовкой оплаты.",
  "Add a payment QR code before preparing payment.": "Добавьте QR-код перед подготовкой оплаты.",
  "Unable to read the payment QR image.": "Не удалось прочитать изображение QR-кода.",
  "A payment card font is not installed on the server.": "На сервере не установлен шрифт для карточки оплаты.",
  "Install a CJK font to render the factory name.": "На сервере нужен шрифт с поддержкой китайского названия фабрики.",
  "The payment email is being sent.": "Письмо поставщику ещё отправляется.",
  "Check delivery before confirming a resend.": "Проверьте доставку письма перед повторной отправкой.",
  'Uploaded by supplier': 'Загружено поставщиком',
  'Tracking list': 'Список треков',
  'Logistics waybill': 'Накладная',
  'Supplier can upload a proforma, amount, tracking number and shipment date.': 'Поставщик может загрузить проформу, указать сумму, трек и дату отгрузки.',
  'Unable to copy link. Allow clipboard access and try again.': 'Не удалось скопировать ссылку. Разрешите доступ к буферу обмена и повторите попытку.',
  'Proforma amounts require manager verification. New tracking numbers are added without duplicates.': 'Суммы по проформам требуют проверки менеджером. Новые треки добавляются без повторов.',
  'Tracking unchanged': 'Треки не изменены',
  'Links': 'Ссылки', 'For supplier': 'Поставщику',
  "Supplier order": "Заказ поставщику",
  "Customer order": "Заказ покупателя",
  "Sample order": "Заказ образцов",
  "Order details": "Основное",
  "Production and deadlines": "Производство и сроки",
  "Payment": "Оплата",
  "Comments": "Комментарии",
  "Supplier access and received data": "Ссылка поставщику и полученные данные",
  "Replace supplier link": "Заменить ссылку поставщику",
  "Create supplier link": "Создать ссылку поставщику",
  "Disable link": "Отключить ссылку",
  "Supplier link": "Ссылка поставщику",
  "External access is closed for this order status.": "Для этого статуса заказа внешний доступ закрыт.",
  "Supplier link is active.": "Ссылка поставщику активна.",
  "Supplier link is disabled.": "Ссылка поставщику отключена.",
  "Anyone with this link can submit data for this order. Copy it now; creating another link disables the previous one.": "Любой получивший ссылку может отправить данные к этому заказу. Скопируйте её сейчас; создание новой ссылки отключит предыдущую.",
  "Copy link": "Копировать ссылку",
  "Received from supplier": "Получено от поставщика",
  "Refresh": "Обновить",
  "Proforma amounts require manager verification. Existing tracking details are not overwritten. Open Files to download proformas.": "Суммы по проформам требуют проверки менеджером. Заполненные данные отгрузки не перезаписываются. Проформы доступны во вкладке «Файлы».",
  "No supplier submissions yet.": "Поставщик пока не отправлял данные.",
  "Via supplier link": "По ссылке поставщика",
  "Proforma": "Проформа",
  "Proforma amount, CNY": "Сумма по проформе, CNY",
  "Added to order": "Добавлено в заказ",
  "Requires verification": "Требует проверки",
  "Unable to load supplier data.": "Не удалось загрузить данные поставщика.",
  "Replace the link? The previous link will stop working.": "Заменить ссылку? Предыдущая перестанет работать.",
  "Unable to create supplier link. Check the order status.": "Не удалось создать ссылку. Проверьте статус заказа.",
  "Unable to disable supplier link.": "Не удалось отключить ссылку.",
  "Link copied.": "Ссылка скопирована.",
  "Proforma · supplier link": "Проформа · ссылка поставщику",
  "Supplier submission": "Данные от поставщика",
  "Automatically assigned order number": "Номер присваивается автоматически",
  'Yes': 'Да', 'No': 'Нет', 'Attachment': 'Файл',
  'Search by SKU, order#, supplier, trip...': 'Поиск по артикулу, заказу, поставщику, поездке...',
  'Add at least one position before sending the order.': 'Добавьте хотя бы одну позицию перед отправкой заказа.',
  'Save changes before sending the order.': 'Сохраните изменения перед отправкой заказа.',

  'Samples and trips': 'Образцы и поездки',
  'New sample order': 'Новый заказ образцов', 'Edit sample order': 'Заказ образцов',
  'Trip / exhibition / meeting': 'Поездка / выставка / место встречи',
  'Filter by trip or exhibition...': 'Поиск по поездке или выставке...',
  'For example: Guangzhou exhibition': 'Например: выставка Гуанчжоу',
  'Optional. You can save an order with only a supplier.': 'Необязательно. Для сохранения заказа достаточно поставщика.',
  'Additional details': 'Дополнительные сведения',

  'Other': 'Другое', 'Comment': 'Комментарий', 'Write-off report': 'Отчёт по списаниям',
  'Unable to add department.': 'Не удалось добавить отдел.',
  'Departments': 'Отделы', 'No department': 'Без отдела',
  'Archive department': 'Архивировать отдел', 'Restore department': 'Восстановить отдел',
  'Department has been added.': 'Отдел добавлен.', 'Department has been saved.': 'Отдел сохранён.',
  'Department has been archived.': 'Отдел архивирован.', 'Department has been restored.': 'Отдел восстановлен.',
  'Unable to update department.': 'Не удалось обновить отдел.',
  'Expand employee details': 'Раскрыть карточку сотрудника', 'Collapse employee details': 'Свернуть карточку сотрудника',
  'Expires at': 'Действует до', 'Resend invitation': 'Отправить приглашение повторно',
  'Revoke invitation': 'Отозвать приглашение', 'Invitation has been resent.': 'Приглашение отправлено повторно.',
  'Invitation has been revoked.': 'Приглашение отозвано.', 'Unable to update invitation.': 'Не удалось обновить приглашение.',
  'Unable to send invitation email. Please try again.': 'Не удалось отправить письмо с приглашением. Попробуйте ещё раз.',
  'Invitation is invalid or expired.': 'Приглашение недействительно или срок его действия истёк.',
  'A department with this name already exists.': 'Отдел с таким названием уже существует.',
  'Use Russian and English names.': 'Укажите названия на русском и английском.',
  'Department names must be at most 150 characters.': 'Название отдела не должно превышать 150 символов.',
  'Department is not available for your company.': 'Этот отдел недоступен для вашей компании.',

  'Supplier Orders': 'Заказы поставщикам', 'Customer Orders': 'Заказы покупателей',
  'Products': 'Товары', 'Warehouse': 'Склад', 'Counterparties': 'Контрагенты', 'Profile': 'Профиль',
  'Login': 'Войти', 'Register': 'Регистрация', 'Email': 'Электронная почта', 'Password': 'Пароль',
  'Confirm Password': 'Повторите пароль', 'Confirm password': 'Повторите пароль', 'Username': 'Имя пользователя',
  'Forgot password?': 'Забыли пароль?', 'Forgot Password': 'Восстановление пароля',
  'Reset Password': 'Сбросить пароль', 'Send Reset Code': 'Отправить код', 'Reset Code': 'Код сброса',
  'New Password': 'Новый пароль', 'Verify Your Email': 'Подтверждение почты', 'Verification Code': 'Код подтверждения',
  'Verify': 'Подтвердить', 'Company Name': 'Название компании', 'Country of business': 'Страна ведения бизнеса',
  'Interface language': 'Язык интерфейса', 'Company language': 'Язык компании', 'Russian': 'Русский', 'English': 'Английский',
  'Status': 'Статус', 'Actions': 'Действия', 'Name': 'Название', 'SKU': 'Артикул', 'Supplier': 'Поставщик',
  'Customer': 'Покупатель', 'Category': 'Категория', 'Unit': 'Единица', 'Quantity unit': 'Единица измерения',
  'Categories': 'Категории', 'Units': 'Единицы измерения', 'Color': 'Цвет', 'Description': 'Описание',
  'Available': 'Доступно', 'Expected': 'Ожидается', 'Minimum': 'Минимум', 'Minimum stock': 'Минимальный остаток',
  'Monthly use': 'Расход в месяц', 'Average consumption per month': 'Средний расход в месяц',
  'Average monthly consumption': 'Средний расход в месяц',
  'Purchase batch': 'Закупочная партия', 'Projected': 'Прогнозный остаток',
  'Recommended order': 'Рекомендуемый заказ', 'Deficit at delivery': 'Дефицит к поставке',
  'Forecast': 'Прогноз', 'Manual': 'Ручной', 'Automatic from shipments': 'Автоматически по отгрузкам',
  'Normal': 'Норма', 'Out of stock': 'Нет в наличии', 'Below minimum': 'Ниже минимума',
  'Order required': 'Требуется заказ', 'Incoming covers demand': 'Поставка покрывает потребность',
  'No forecast': 'Нет прогноза', 'No forecast data': 'Нет данных для прогноза',
  'Requires attention': 'Требуют внимания', 'Attention': 'Внимание',
  'Add Counterparty': 'Добавить контрагента', 'Create customer': 'Создать покупателя', 'Create supplier': 'Создать поставщика',
  'Counterparty': 'Контрагент', 'Unique Code': 'Уникальный код', 'Region': 'Регион', 'Phone': 'Телефон',
  'Address': 'Адрес', 'Type or select': 'Введите или выберите', 'Chinese': 'Китайский', 'Local': 'Местный',
  'All': 'Все', 'Active': 'Активные', 'Archived': 'Архивные', 'Archive': 'В архив', 'Restore': 'Восстановить', 'Restored': 'Восстановлен',
  'Delete': 'Удалить', 'Delete permanently': 'Удалить навсегда', 'Clear': 'Очистить', 'Cancel': 'Отмена',
  'Close': 'Закрыть', 'Reset': 'Сбросить', 'Save': 'Сохранить', 'Edit': 'Изменить', 'Add': 'Добавить',
  'Create new item': 'Создать новое значение', 'Creating new item': 'Создание нового значения',
  'Editing selected item': 'Редактирование выбранного значения', 'Add new item': 'Добавить новое значение',
  'Save changes': 'Сохранить изменения',
  'Russian name': 'Название на русском', 'English name': 'Название на английском',
  'Delete selected item': 'Удалить выбранное значение',
  'Remove position': 'Удалить позицию', 'Delete attachment': 'Удалить вложение',
  'Loading...': 'Загрузка...', 'Loading settings...': 'Загрузка настроек...', 'Loading employees...': 'Загрузка сотрудников...',
  'Loading stock control...': 'Загрузка контроля остатков...', 'No orders yet.': 'Заказов пока нет.',
  'No positions yet.': 'Позиций пока нет.', 'No products found.': 'Товары не найдены.',
  'No counterparties yet.': 'Контрагентов пока нет.', 'No warehouse items found.': 'Складские позиции не найдены.',
  'No warehouse control data is available.': 'Данные контроля остатков отсутствуют.',
  'No warehouse products have a minimum stock configured.': 'Нет складских товаров с настроенным минимальным остатком.',
  'Search by name or SKU...': 'Поиск по названию или артикулу...',
  'Find product by name or SKU...': 'Найти товар по названию или артикулу...',
  'Search warehouse items...': 'Поиск по складу...', 'Search by name/code/email...': 'Поиск по названию, коду или почте...',
  'Search by SKU, order#, supplier, track...': 'Поиск по артикулу, заказу, поставщику или треку...',
  'Search by order#, customer, track...': 'Поиск по заказу, покупателю или треку...',
  'Select...': 'Выберите...', 'Select supplier...': 'Выберите поставщика...', 'Select customer...': 'Выберите покупателя...',
  'Select category...': 'Выберите категорию...', 'Select unit...': 'Выберите единицу...', 'Select status...': 'Выберите статус...',
  'Filter by category...': 'Фильтр по категории...', 'Filter by supplier...': 'Фильтр по поставщику...',
  'Category...': 'Категория...', 'Supplier...': 'Поставщик...', 'Customer...': 'Покупатель...',
  'All stock statuses': 'Все состояния остатков', 'Only available': 'Только в наличии',
  'Order': 'Заказ', 'Order#': 'Заказ №', 'Order Number': 'Номер заказа', 'Date': 'Дата', 'Qty': 'Количество',
  'Total': 'Итого', 'Subtotal': 'Подытог', 'Currency': 'Валюта', 'Amount CNY': 'Сумма, CNY', 'CNY': 'CNY',
  'Sent': 'Отправлено', 'Shipment': 'Отгрузка', 'Delivery': 'Доставка', 'Track Number': 'Трек-номер',
  'Shipping Address': 'Адрес доставки', 'Shipping Code': 'Код доставки', 'Payment Date': 'Дата оплаты',
  'Customer Comment': 'Комментарий покупателю', 'Supplier Comment': 'Комментарий поставщику',
  'Comment to customer': 'Комментарий покупателю', 'Comment to supplier': 'Комментарий поставщику',
  'Save order before creating a supplier link.': 'Сохраните заказ перед созданием ссылки поставщику.',
  'Internal Comment': 'Внутренний комментарий', 'Positions': 'Позиции', 'Attachments': 'Вложения', 'Files': 'Файлы',
  'Related documents': 'Связанные документы', 'Change History': 'История изменений',
  'Product Change History': 'История изменений товара', 'Created At:': 'Создано:', 'Created By:': 'Создал:',
  'Updated At:': 'Обновлено:', 'Updated By:': 'Обновил:', 'Field': 'Поле',
  'Purchase Price': 'Закупочная цена', 'Purchase price': 'Закупочная цена', 'Sale Price': 'Цена продажи',
  'Sale price': 'Цена продажи', 'Purchase / Sale Price': 'Цена закупки / продажи',
  'Purchase / Cost / Sale': 'Закупка / себестоимость / продажа', 'Cost price': 'Себестоимость',
  'Sale price calculation': 'Расчёт цены продажи', 'Automatic': 'Автоматический',
  'Automatic price for comparison': 'Автоматическая цена для сравнения',
  'Only a company administrator can set a manual sale price.': 'Ручную цену продажи может устанавливать только администратор компании.',
  'Only a company administrator can change the sale price.': 'Изменять цену продажи может только администратор компании.',
  'Clear the price to calculate it automatically.': 'Очистите поле, чтобы рассчитать цену автоматически.',
  'Markup, %': 'Наценка, %', 'Applied markup': 'Применённая наценка',
  'product category': 'категория товара', 'company settings': 'настройки компании',
  'Defective': 'Брак', 'Physical stock': 'Физический остаток', 'Operations': 'Операции',
  'Manage stock': 'Операции', 'Warehouse operation': 'Операция со складом', 'Operation': 'Операция',
  'Return defect to available stock': 'Вернуть брак в доступный остаток',
  'Write off unusable defect': 'Списать непригодный брак',
  'Write off available stock': 'Списать доступный товар',
  'Reason': 'Причина', 'Marketing and internal use': 'Маркетинг и внутреннее использование',
  'Damage during storage': 'Повреждение при хранении', 'Inventory adjustment': 'Корректировка после инвентаризации',
  'Enter a positive quantity.': 'Введите количество больше нуля.',
  'Select a write-off reason.': 'Выберите причину списания.',
  'Unable to save warehouse operation.': 'Не удалось сохранить складскую операцию.',
  'Sale price cannot be negative.': 'Цена продажи не может быть отрицательной.',
  'Calculated from purchase price, exchange rates, logistics, internal costs and packaging.': 'Рассчитывается из закупочной цены, курсов валют, логистики, внутренних расходов и упаковки.',
  'Weight per unit is empty. Cost and automatic sale price will remain zero. Continue?': 'Вес единицы не указан. Себестоимость и автоматическая цена продажи останутся нулевыми. Продолжить?',
  'Discount, %': 'Скидка, %', 'Discount amount': 'Сумма скидки', 'Order discount, %': 'Скидка заказа, %',
  'Defect qty': 'Количество брака', 'Weight per unit, kg': 'Вес единицы, кг',
  'Warehouse analytics': 'Аналитика склада', 'Warehouse product comparison': 'Сравнение складских товаров',
  'Warehouse analytics metric': 'Показатель аналитики склада', 'Warehouse stock control': 'Контроль складских остатков',
  'Download Excel': 'Скачать Excel', 'Export': 'Экспорт', 'Open summary': 'Открыть сводку', 'Open warehouse': 'Открыть склад',
  'Check company settings': 'Проверьте настройки компании', 'Open settings': 'Открыть настройки', 'Later': 'Позже',
  'Company settings': 'Настройки компании', 'Company details for documents': 'Реквизиты компании для документов',
  'Company logo': 'Логотип компании', 'Company phone': 'Телефон компании', 'Company address': 'Адрес компании',
  'China warehouse address': 'Адрес склада в Китае', 'Bank details': 'Банковские реквизиты',
  'Pricing settings': 'Настройки ценообразования', 'CNY to local rate': 'Курс CNY к местной валюте',
  'USD to local rate': 'Курс USD к местной валюте', 'Logistics USD/kg': 'Логистика, USD/кг',
  'Internal logistics, %': 'Внутренняя логистика, %', 'Retail tax, %': 'Налог с продажи, %',
  'Acquiring fee, %': 'Эквайринг, %', 'Packaging fee, %': 'Упаковка, %', 'Margin, %': 'Маржа, %',
  'Average delivery lead, calendar days': 'Средний срок поставки, календарных дней',
  'Company time zone': 'Часовой пояс компании', 'Weekly warehouse stock notification': 'Еженедельное уведомление по остаткам',
  'Notification day': 'День уведомления', 'Notification time': 'Время уведомления',
  'Automatic consumption history': 'История для автоматического расхода',
  '30 days': '30 дней', '7 days': '7 дней', '30 days — reacts faster': '30 дней — быстрее реагирует',
  '90 days — recommended': '90 дней — рекомендуется', '180 days — more stable': '180 дней — стабильнее',
  'Monday': 'Понедельник', 'Tuesday': 'Вторник', 'Wednesday': 'Среда', 'Thursday': 'Четверг',
  'Friday': 'Пятница', 'Saturday': 'Суббота', 'Sunday': 'Воскресенье',
  'Profile details': 'Данные профиля', 'Edit profile': 'Редактировать профиль',
  'Update your contact information and photo': 'Обновите контактные данные и фотографию',
  'First name': 'Имя', 'Last name': 'Фамилия', 'Middle name': 'Отчество', 'Mobile phone': 'Мобильный телефон',
  'Work email': 'Рабочая почта', 'Personal email': 'Личная почта', 'Position': 'Должность',
  'Department': 'Отдел', 'Birth date': 'Дата рождения', 'Hire date': 'Дата приёма',
  'not filled': 'не указано',
  'Notification language': 'Язык интерфейса', 'Active company': 'Текущая компания',
  'Invite employee': 'Пригласить сотрудника', 'Employees': 'Сотрудники', 'Employee email': 'Почта сотрудника',
  'Access role': 'Роль доступа', 'Role': 'Роль', 'Roles': 'Роли', 'Admin': 'Администратор',
  'Manager': 'Менеджер', 'Viewer': 'Наблюдатель', 'Pending invitations': 'Ожидающие приглашения',
  'admin': 'Администратор', 'manager': 'Менеджер', 'viewer': 'Наблюдатель',
  'active': 'Активен', 'disabled': 'Уволен', 'pending': 'Ожидает', 'Company admin': 'Администратор компании',
  'Accept invitation': 'Принять приглашение', 'Go to login': 'Перейти ко входу',
  'Notification filter': 'Фильтр уведомлений', 'Unread': 'Непрочитанные', 'No unread notifications': 'Непрочитанных уведомлений нет',
  'to deposit': 'на депозит', 'Notifications': 'Уведомления', 'Mark all as read': 'Прочитать все', 'No notifications': 'Уведомлений нет',
  'Stored for 30 days': 'Хранятся 30 дней', 'Hide notification': 'Скрыть уведомление',
  'New': 'Новое', 'Resolved': 'Решено', 'Today': 'Сегодня', 'Open': 'Открыть',
  'In progress': 'В работе', 'Shipped': 'Отгружено', 'Completed': 'Завершено',
  'Cancelled': 'Отменено', 'In production': 'В производстве', 'In transit': 'В пути',
  'Received': 'Получено', 'Blocked': 'Заблокировано', 'General': 'Общая',
  'pcs': 'шт.', 'Pieces': 'Штуки', 'kg': 'кг', 'Kilograms': 'Килограммы', 'g': 'г', 'Grams': 'Граммы',
  'm': 'м', 'Meters': 'Метры', 'm2': 'м²', 'Square meters': 'Квадратные метры',
  'm3': 'м³', 'Cubic meters': 'Кубические метры', 'box': 'кор.', 'Boxes': 'Коробки', 'set': 'компл.', 'Sets': 'Комплекты',
  'directory.category.General': 'Общая',
  'directory.unit.pcs': 'шт.', 'directory.unit.kg': 'кг', 'directory.unit.g': 'г', 'directory.unit.m': 'м',
  'directory.unit.m2': 'м²', 'directory.unit.m3': 'м³', 'directory.unit.box': 'кор.', 'directory.unit.set': 'компл.',
  'directory.counterpartyStatus.New': 'Новый', 'directory.counterpartyStatus.Active': 'Активный',
  'directory.counterpartyStatus.Blocked': 'Заблокирован',
  'directory.customerOrderStatus.New': 'Новый', 'directory.customerOrderStatus.In progress': 'В работе',
  'directory.customerOrderStatus.Shipped': 'Отгружен', 'directory.customerOrderStatus.Completed': 'Завершён',
  'directory.customerOrderStatus.Cancelled': 'Отменён',
  'directory.supplierOrderStatus.New': 'Новый', 'directory.supplierOrderStatus.In production': 'В производстве',
  'directory.supplierOrderStatus.In transit': 'В пути', 'directory.supplierOrderStatus.Received': 'Получен',
  'directory.supplierOrderStatus.Cancelled': 'Отменён',
  'role.Company admin': 'Администратор компании', 'role.WED manager': 'Менеджер ВЭД',
  'role.Sales manager': 'Менеджер продаж', 'role.Financial analyst': 'Финансовый аналитик',
  'role.Warehouse manager': 'Менеджер склада', 'role.Viewer': 'Наблюдатель',
  'Unable to update employee role.': 'Не удалось изменить роль сотрудника.',
  'Top 10': 'Топ-10', 'Top 20': 'Топ-20', 'Top 30': 'Топ-30', 'Ranking size': 'Размер рейтинга',
  'Supplier analytics': 'Аналитика поставщиков', 'Customer analytics': 'Аналитика покупателей',
  'Quick report periods': 'Быстрый выбор периода', 'This month': 'Этот месяц', 'From': 'С', 'To': 'По',
  'Toggle navigation': 'Открыть меню', '← Back to Orders': '← Назад к заказам',
  '+ Add Counterparty': '+ Добавить контрагента', '+ Add Order': '+ Добавить заказ',
  '+ Add Product': '+ Добавить товар', 'Apply': 'Применить', 'Next': 'Далее', 'Previous': 'Назад',
  'Export orders': 'Экспорт заказов', 'Invite': 'Пригласить', 'Change photo': 'Изменить фото',
  'Image': 'Изображение', 'Image Preview': 'Предпросмотр изображения', 'Code': 'Код',
  'Contact information': 'Контактные данные', 'Directories': 'Справочники', 'Employee profile': 'Профиль сотрудника',
  'Quantity': 'Количество', 'Reason': 'Причина', 'Source': 'Источник', 'Symbol': 'Символ',
  'System role': 'Системная роль', 'User': 'Пользователь', 'Warehouse item': 'Складская позиция',
  'China Exit Date': 'Дата отправки из Китая', 'Production Due': 'Срок производства',
  'Plan Receipt': 'Плановое поступление', 'Logistic Invoice#': 'Счёт логистики №',
  'QR': 'QR', 'QR Code': 'QR-код', 'QR Code Image': 'Изображение QR-кода', 'Payment QR': 'QR для оплаты',
  'Stock control': 'Контроль остатков', 'Consumption calculation': 'Расчёт расхода',
  'Automatic mode uses the history period configured for the company.': 'Автоматический режим использует период истории, заданный для компании.',
  'Each warehouse product can use a manual monthly value or an automatic value calculated from actual shipments.': 'Для каждого складского товара можно задать расход вручную или рассчитывать его автоматически по фактическим отгрузкам.',
  'The quantity that should remain available in the warehouse.': 'Количество товара, которое должно оставаться доступным на складе.',
  'Used to forecast the balance by the next delivery.': 'Используется для прогноза остатка к следующей поставке.',
  'Roll, box, or supplier lot used to round the suggested order.': 'Рулон, коробка или партия поставщика, до которой округляется рекомендуемый заказ.',
  'The notification is created on the first app activity after this time.': 'Уведомление создаётся при первом открытии приложения после указанного времени.',
  'Blank dates mean all time. Cancelled orders are excluded. Search and status filters on the page do not affect this report.': 'Пустые даты означают весь период. Отменённые заказы не учитываются. Поиск и фильтр статуса на странице на этот отчёт не влияют.',
  'Archived product is read-only. Restore it before editing.': 'Архивный товар доступен только для просмотра. Восстановите его перед редактированием.',
  'Remove discounts from product lines before setting an order discount.': 'Перед установкой скидки на заказ уберите скидки у отдельных позиций.',
  'Remove the order discount before setting discounts on product lines.': 'Перед установкой скидок на позиции уберите общую скидку заказа.',
  'Changing country updates the company currency, exchange rates, and default tax rate.': 'При смене страны обновятся валюта компании, курсы и ставка налога по умолчанию.',
  'We use this to set the default currency, tax rate, and exchange rates.': 'По стране настраиваются валюта, налоговая ставка и курсы валют по умолчанию.',
  'Thanks for using ChinaTradeERP. We filled the basic company settings from your business country.': 'Спасибо, что используете ChinaTradeERP. Основные настройки компании заполнены на основе выбранной страны.',
  'Please check exchange rates, tax rate, and pricing settings so orders and product prices are calculated correctly.': 'Проверьте курсы валют, налог и настройки цен, чтобы суммы заказов и цены товаров рассчитывались правильно.',
  'At least 8 characters, one uppercase letter and one number.': 'Не менее 8 символов, одна заглавная буква и одна цифра.',
  'Enter the 6-digit code sent to your email': 'Введите шестизначный код из письма',
  'Company name is required and must be unique.': 'Название компании обязательно и должно быть уникальным.',
  'Country of business is required.': 'Укажите страну ведения бизнеса.', 'Password is required.': 'Введите пароль.',
  'Username is required.': 'Введите имя пользователя.', 'Valid email is required.': 'Введите корректный адрес электронной почты.',
  'Passwords do not match.': 'Пароли не совпадают.',
  'An existing account can be invited to another company.': 'Существующий аккаунт можно пригласить в другую компанию.',
  'This email already has an account. Sign in first, then open this invitation again.': 'Для этой почты уже есть аккаунт. Сначала войдите, затем снова откройте приглашение.',
  'You can accept this invitation with your existing account.': 'Вы можете принять это приглашение через существующий аккаунт.',
  'Add an employee to': 'Добавить сотрудника в', 'Select region...': 'Выберите регион...',
  'Select role...': 'Выберите роль...', 'Selected:': 'Выбрано:', 'Selection changed': 'Выбор изменён',
  'No changes found.': 'Изменений нет.', 'No data for the selected filters.': 'По выбранным фильтрам данных нет.',
  'Unspecified': 'Не указано', 'Selected products': 'Выбрано товаров', 'Top': 'Топ', 'of': 'из', 'Value': 'Значение',
  'days': 'дн.',
  'No employees in this list.': 'В этом списке нет сотрудников.', 'No pending invitations.': 'Нет ожидающих приглашений.',
  'No matches': 'Совпадений нет', 'No status': 'Без статуса', 'Parent customer order is not linked.': 'Связанный заказ покупателя не указан.',
  'Loading analytics...': 'Загрузка аналитики...', 'Loading invitation...': 'Загрузка приглашения...',
  'Dismiss': 'Уволить', 'Dismissed': 'Уволен', 'Dismissed at': 'Дата увольнения',
  'Active employees': 'Активные', 'Dismissed employees': 'Уволенные', 'Dismissed on': 'Уволен',
  'Dismiss employee': 'Уволить сотрудника', 'from company': 'из компании', 'this company': 'этой компании',
  'Reason': 'Причина',
  'Drag photo, use mouse wheel to zoom': 'Перетаскивайте фото, масштабируйте колёсиком мыши',
  'Order date from': 'Дата заказа с', 'Pricing settings for': 'Настройки цен для', 'Product': 'Товар',
  'by': 'от', 'invited': 'приглашён',
  'Archived': 'В архиве', 'Updated': 'Обновлено', 'delivery lead': 'срок поставки',
  'calendar days': 'календарных дней', 'your company': 'вашу компанию',
  '1 year': '1 год', '6 months': '6 месяцев', 'All customers': 'Все покупатели', 'All suppliers': 'Все поставщики',
  'All time': 'За всё время', 'Automatic value': 'Автоматическое значение', 'Manual value': 'Ручное значение',
  'Preliminary automatic value': 'Предварительное автоматическое значение', 'Insufficient history': 'Недостаточно истории',
  'Not configured': 'Не настроено', 'CNY amount': 'Сумма в CNY', 'Local amount': 'Сумма в местной валюте',
  'Total, CNY': 'Итого, CNY', 'Total, local': 'Итого в местной валюте',
  'Item purchase price, CNY': 'Закупочная цена позиции, CNY', 'Item sale price': 'Цена продажи позиции',
  'Add Customer': 'Добавить покупателя', 'Add Supplier': 'Добавить поставщика', 'Add Product': 'Добавить товар', 'Edit Product': 'Редактирование товара', 'Create': 'Создать',
  'Create Order': 'Создать заказ', 'New Order': 'Новый заказ', 'Edit Order': 'Изменить заказ',
  'Update Order': 'Обновить заказ', 'Create supplier orders': 'Создать заказы поставщикам',
  'Update supplier orders': 'Обновить заказы поставщикам', 'Customer order': 'Заказ покупателя',
  'Supplier order': 'Заказ поставщику', 'Customer order status': 'Статус заказа покупателя',
  'Supplier order status': 'Статус заказа поставщику', 'Customer order statuses': 'Статусы заказов покупателей',
  'Supplier order statuses': 'Статусы заказов поставщикам', 'Counterparty status': 'Статус контрагента',
  'Counterparty statuses': 'Статусы контрагентов', 'Customer role': 'Роль покупателя', 'Supplier role': 'Роль поставщика',
  'Customer report': 'Отчёт по покупателям', 'Supplier report': 'Отчёт по поставщикам',
  'Download report': 'Скачать отчёт', 'Downloading...': 'Скачивание...', 'Refreshing...': 'Обновление...',
  'Saving...': 'Сохранение...', 'Sending...': 'Отправка...', 'Creating...': 'Создание...', 'Updating...': 'Обновление...',
  'Accepting...': 'Принятие...', 'Dismissing...': 'Увольнение...', 'Wait...': 'Подождите...',
  'Create account': 'Создать аккаунт', 'Creating account...': 'Создание аккаунта...', 'Logging out...': 'Выход...',
  'Save profile': 'Сохранить профиль', 'Save settings': 'Сохранить настройки', 'Send invitation': 'Отправить приглашение',
  'Send to Customer': 'Отправить покупателю', 'Send to Supplier': 'Отправить поставщику',
  'Restore product purchase price': 'Вернуть закупочную цену товара', 'Restore product sale price': 'Вернуть цену продажи товара',
  'Open QR': 'Открыть QR', 'Product Image': 'Фото товара', 'Profile avatar': 'Фото профиля',
  'Avatar crop preview': 'Предпросмотр фото профиля', 'QR Image': 'Изображение QR', 'QR code': 'QR-код',
  'QR preview': 'Предпросмотр QR', 'Delete selected item': 'Удалить выбранный элемент',
  'New category name': 'Название новой категории', 'New unit name': 'Название новой единицы',
  'No changes to save': 'Нет изменений для сохранения', 'No related documents yet.': 'Связанных документов пока нет.',
  'No related supplier orders.': 'Связанных заказов поставщикам нет.', 'No supplier orders linked yet.': 'Заказы поставщикам пока не связаны.',
  'Company settings have been saved.': 'Настройки компании сохранены.', 'Counterparty saved': 'Контрагент сохранён',
  'Invitation has been sent.': 'Приглашение отправлено.', 'Order created': 'Заказ создан', 'Order saved': 'Заказ сохранён',
  'Order sent': 'Заказ отправлен', 'Product archived': 'Товар перемещён в архив', 'Product deleted': 'Товар удалён',
  'Product restored': 'Товар восстановлен', 'Password updated successfully.': 'Пароль успешно изменён.',
  'Reset code sent to your email.': 'Код сброса отправлен на вашу почту.',
  'Email successfully verified! Redirecting...': 'Почта подтверждена. Переходим дальше...',
  'Please enter SKU': 'Введите артикул', 'Please enter a product name': 'Введите название товара',
  'Please enter counterparty name': 'Введите название контрагента', 'Please select a supplier': 'Выберите поставщика',
  'Please select a country from the list.': 'Выберите страну из списка.',
  'Select at least one role: supplier or customer.': 'Выберите хотя бы одну роль: поставщик или покупатель.',
  'Select supplier before adding positions.': 'Перед добавлением позиций выберите поставщика.',
  'Select a customer before saving the order.': 'Перед сохранением заказа выберите покупателя.',
  'End date must be on or after start date.': 'Дата окончания должна быть не раньше даты начала.',
  'The end date must be on or after the start date.': 'Дата окончания должна быть не раньше даты начала.',
  'Warehouse control quantities must be valid positive values.': 'Значения контроля остатков должны быть корректными положительными числами.',
  'Email not provided.': 'Электронная почта не указана.', 'Password is too weak.': 'Пароль слишком простой.',
  'Something went wrong.': 'Что-то пошло не так.', 'Login failed.': 'Не удалось войти.',
  'Registration failed.': 'Не удалось зарегистрироваться.', 'Verification failed.': 'Не удалось подтвердить почту.',
  'Failed to reset password.': 'Не удалось сбросить пароль.', 'Invitation is invalid or expired.': 'Приглашение недействительно или устарело.',
  'Invitation token is missing.': 'В приглашении отсутствует токен.', 'Unable to accept invitation.': 'Не удалось принять приглашение.',
  'Unable to create counterparty': 'Не удалось создать контрагента', 'Unable to create supplier orders': 'Не удалось создать заказы поставщикам',
  'Unable to delete counterparty.': 'Не удалось удалить контрагента.', 'Unable to delete file.': 'Не удалось удалить файл.',
  'Unable to delete order.': 'Не удалось удалить заказ.', 'Unable to dismiss employee.': 'Не удалось отключить сотрудника.',
  'Unable to download report. Please try again.': 'Не удалось скачать отчёт. Попробуйте ещё раз.',
  'Unable to download warehouse stock control.': 'Не удалось скачать отчёт контроля остатков.',
  'Unable to export orders.': 'Не удалось выгрузить заказы.', 'Unable to export the warehouse report.': 'Не удалось выгрузить складской отчёт.',
  'Unable to load change history.': 'Не удалось загрузить историю изменений.', 'Unable to load company settings.': 'Не удалось загрузить настройки компании.',
  'Unable to load employees.': 'Не удалось загрузить сотрудников.', 'Unable to load order.': 'Не удалось загрузить заказ.',
  'Unable to load orders': 'Не удалось загрузить заказы', 'Unable to load product history.': 'Не удалось загрузить историю товара.',
  'Unable to load product.': 'Не удалось загрузить товар.', 'Unable to load products': 'Не удалось загрузить товары',
  'Unable to load reference data.': 'Не удалось загрузить справочники.', 'Unable to load warehouse analytics.': 'Не удалось загрузить аналитику склада.',
  'Unable to load warehouse stock control.': 'Не удалось загрузить контроль остатков.', 'Unable to load warehouse.': 'Не удалось загрузить склад.',
  'Unable to save company settings.': 'Не удалось сохранить настройки компании.',
  'Unable to save order before adding positions.': 'Не удалось сохранить заказ перед добавлением позиций.',
  'Unable to save order.': 'Не удалось сохранить заказ.', 'Unable to save order. Please check the fields.': 'Не удалось сохранить заказ. Проверьте поля.',
  'Unable to save product': 'Не удалось сохранить товар', 'Unable to save profile': 'Не удалось сохранить профиль',
  'Unable to send invitation.': 'Не удалось отправить приглашение.', 'Unable to send order.': 'Не удалось отправить заказ.',
  'Unable to switch company': 'Не удалось переключить компанию', 'Save error': 'Ошибка сохранения',
  'Delete this counterparty?': 'Удалить этого контрагента?', 'Delete this file?': 'Удалить этот файл?',
  'Delete this order?': 'Удалить этот заказ?', 'Delete this product permanently?': 'Удалить этот товар навсегда?',
  'Move this product to archive?': 'Переместить этот товар в архив?', 'Save changes before leaving?': 'Сохранить изменения перед выходом?',
  'Leave without saving changes?': 'Выйти без сохранения изменений?', 'Send order to customer?': 'Отправить заказ покупателю?',
  'Send order to supplier?': 'Отправить заказ поставщику?',
  'Permanently delete this product? This action cannot be undone.': 'Удалить товар навсегда? Это действие нельзя отменить.',
  'Start typing a country...': 'Начните вводить страну...', 'Supplier order date from': 'Дата заказа поставщику с',
  'Supplier order date to': 'Дата заказа поставщику по',
  'Supplier order date to': 'Дата заказа поставщику по',
}

const englishByRussian = Object.fromEntries(Object.entries(ru).map(([english,russian])=>[russian,english]))

function initialLanguage() {
  try {
    const user = JSON.parse(localStorage.getItem('current_user_profile') || 'null')
    const locale = user?.notification_language || user?.company_language_code || localStorage.getItem('app_language')
    return locale === 'en' ? 'en' : 'ru'
  } catch { return 'ru' }
}
export const languageState = reactive({ locale: initialLanguage() })

const originalText = new WeakMap()
const originalAttributes = new WeakMap()
const lastAppliedText = new WeakMap()
const lastAppliedAttributes = new WeakMap()
let listenersInstalled = false
let scheduled = false

export function t(value) {
  if (languageState.locale !== 'ru') return englishByRussian[value] || value
  return ru[value] || (typeof value === 'string' ? translatedDynamic(value) : value)
}

function translatedDynamic(value) {
  const trimmed = value.trim()
  if (ru[trimmed]) return value.replace(trimmed, ru[trimmed])
  let match = trimmed.match(/^Showing (\d+)-(\d+) of (\d+)$/)
  if (match) return value.replace(trimmed, `Показано ${match[1]}–${match[2]} из ${match[3]}`)
  match = trimmed.match(/^Page (\d+) \/ (\d+)$/)
  if (match) return value.replace(trimmed, `Страница ${match[1]} из ${match[2]}`)
  return value
}

function translateElement(root = document.body) {
  if (!root) return
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  let node
  while ((node = walker.nextNode())) {
    if (!node.parentElement || ['SCRIPT', 'STYLE'].includes(node.parentElement.tagName)) continue
    if (node.parentElement.closest('[data-i18n-skip]')) continue
    if (!originalText.has(node)) originalText.set(node, node.nodeValue)
    const lastApplied = lastAppliedText.get(node)
    if (lastApplied !== undefined && node.nodeValue !== lastApplied) {
      originalText.set(node, node.nodeValue)
    }
    const source = originalText.get(node)
    const translated = node.parentElement.closest('[data-chat-ui]')
      ? translateChatText(source, languageState.locale)
      : languageState.locale === 'ru' ? translatedDynamic(source) : source
    if (node.nodeValue !== translated) node.nodeValue = translated
    lastAppliedText.set(node, translated)
  }
  const elements = root.querySelectorAll ? [root, ...root.querySelectorAll('[placeholder], [title], [aria-label]')] : []
  elements.forEach(element => {
    if (!(element instanceof Element)) return
    if (element.closest('[data-i18n-skip]') || element.hasAttribute('data-i18n-attributes-skip')) return
    let originals = originalAttributes.get(element)
    if (!originals) {
      originals = {}
      for (const name of ['placeholder', 'title', 'aria-label']) {
        if (element.hasAttribute(name)) originals[name] = element.getAttribute(name)
      }
      originalAttributes.set(element, originals)
    }
    let lastApplied = lastAppliedAttributes.get(element)
    if (!lastApplied) {
      lastApplied = {}
      lastAppliedAttributes.set(element, lastApplied)
    }
    for (const [name, source] of Object.entries(originals)) {
      const current = element.getAttribute(name)
      if (lastApplied[name] !== undefined && current !== lastApplied[name]) {
        originals[name] = current
      }
      const currentSource = originals[name]
      const translated = element.closest('[data-chat-ui]')
        ? translateChatText(currentSource, languageState.locale)
        : languageState.locale === 'ru' ? (ru[currentSource] || currentSource) : currentSource
      if (element.getAttribute(name) !== translated) element.setAttribute(name, translated)
      lastApplied[name] = translated
    }
  })
}

function scheduleTranslation() {
  if (scheduled) return
  scheduled = true
  queueMicrotask(() => {
    scheduled = false
    translateElement()
  })
}

export function refreshTranslations() {
  scheduleTranslation()
}

export function setLanguage(locale) {
  languageState.locale = locale === 'en' ? 'en' : 'ru'
  localStorage.setItem('app_language', languageState.locale)
  scheduleTranslation()
  window.dispatchEvent(new CustomEvent('language-changed', { detail: languageState.locale }))
}

// New audit values use profile names; keep role-suffix translation for older cached responses.
export function auditActor(value) {
  if (!value) return '—'
  return String(value).replace(/\((admin|manager|viewer|Admin|Manager|Viewer)\)$/, (_, role) => `(${t(role)})`)
}

export function auditBoolean(field, value) {
  const fields = ['is_archived', 'is_sample', 'is_stock_item', 'is_supplier', 'is_customer', 'has_defects']
  if (fields.includes(field)) {
    if (value === true || value === 'True' || value === 'true') return t('Yes')
    if (value === false || value === 'False' || value === 'false') return t('No')
  }
  return value != null && value !== '' ? value : '—'
}

export function auditDirectory(item, kind) {
  if (!item) return '—'
  return item.translations?.[languageState.locale] || t(`directory.${kind}.${item.name}`).replace(`directory.${kind}.`, '')
}

export function installI18n(app) {
  app.config.globalProperties.$t = t
  app.config.globalProperties.$chatT = value => translateChatText(value, languageState.locale)
  app.config.globalProperties.$auditActor = auditActor
  app.config.globalProperties.$auditBoolean = auditBoolean
  app.config.globalProperties.$auditDirectory = auditDirectory
  app.config.globalProperties.$setLanguage = setLanguage
  if (!listenersInstalled) {
    listenersInstalled = true
    document.addEventListener('click', scheduleTranslation)
    document.addEventListener('change', scheduleTranslation)
    window.addEventListener('popstate', scheduleTranslation)
    // Vue renders asynchronous chat updates after the API response interceptor.
    // Observe only chat UI changes, and translate those roots rather than the ERP tables.
    let chatScheduled = false
    const observer = new MutationObserver(changes => {
      const relevant = changes.some(change => {
        const element = change.target.nodeType === 3 ? change.target.parentElement : change.target
        return element?.closest?.('[data-chat-ui]') || [...change.addedNodes].some(node =>
          node.nodeType === 1 && (node.matches('[data-chat-ui]') || node.querySelector('[data-chat-ui]')))
      })
      if (!relevant || chatScheduled) return
      chatScheduled = true
      queueMicrotask(() => {
        chatScheduled = false
        document.querySelectorAll('[data-chat-ui]').forEach(root => {
          if (!root.parentElement?.closest('[data-chat-ui]')) translateElement(root)
        })
      })
    })
    observer.observe(document.body, { subtree: true, childList: true, characterData: true,
      attributes: true, attributeFilter: ['title', 'placeholder', 'aria-label'] })
  }
  scheduleTranslation()
}
