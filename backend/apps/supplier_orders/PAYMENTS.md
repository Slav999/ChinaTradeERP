# Payment cards and receipt links

## Workflow

1. Save the supplier order with a positive CNY amount, the factory QR image and supplier email.
2. **Payment → Payment card PNG** downloads a compact card: order number, factory, CNY amount, original QR.
3. **Links → Payment link** copies a separate link for the person helping with payment. Repeated clicks reuse
   the same active request. The page shows/downloads the PNG and accepts additional PNG/JPEG/PDF receipts,
   up to 5 files per submission, 5 MB each and 15 MB total. One submission creates one email with all files
   attached and one notification; the files are listed separately in the order. All files must pass checks
   before any are saved. No registration is required. The bearer token is in the URL fragment and Authorization header.
4. A successfully scanned receipt becomes a private order attachment marked **Payment receipt**. The order
   moves to system status `awaiting_shipment` (**Отправлен на отгрузку**) on the first receipt only. An empty payment date is set to the
   company-local date. Existing dates are preserved. History identifies the external payment link as source.
5. The receipt is automatically emailed to the supplier in one compact English/Chinese message with the
   receipt attached, shipping address, and a clickable supplier form link for tracks and shipment date.
   Shipping code is omitted. An existing supplier link is reused; otherwise it is created under the order
   lock. Email URLs use the configured `FRONTEND_URL` (must be a reachable app URL for external suppliers).
   A purchasing notification is addressed to the eligible order creator, then the payment-link
   creator, then active procurement staff. Recipients must have supplier view/manage and purchase view.
6. The supplier's original upload link remains active in `awaiting_shipment`, so they can add tracking later.

The same link accepts multiple screenshots and additional-payment receipts until `shipped`, `in_transit`,
`departed_china` or a closed status. At those transitions existing payment links are revoked permanently.
Subsequent submissions preserve the current working status and payment date. Each new submission has its own
email and notification; retries with the same request UUID are idempotent. Up to 50 receipt files per order.
No paid balance is inferred from screenshots. A receipt is a submitted
confirmation; the application does not independently verify a bank/WeChat/Alipay transaction.

## Prepayment and final payment

An optional `prepayment_amount_cny` configures two explicit stages. In the existing Payment block the
manager selects **Prepayment** or **Final payment** before downloading the card or copying a link.
The card and public page identify the stage in English/Chinese. No advance means the original full-payment flow.

* Advance must be positive and less than the order total. Its receipt records `prepayment_date`, moves the
  order to `in_production`, and emails the factory to start production, with the advance amount and receipts.
* The final stage is available after an advance receipt. It requests order total minus the recorded advance,
  not minus a sum of screenshots. Its receipt records `payment_date` and moves to `awaiting_shipment`.
* Additional advance screenshots remain advance receipts, including after final payment. They never regress
  the status or reset dates. Each stage has a reusable order-scoped link shared by managers. Neither stage
  revokes the other. Both close at shipment / China departure / receipt / cancellation as before.
* Configured advance cannot change after any receipt. The total can be corrected; the final amount follows
  that total. Switching factories after an advance blocks further advance/balance uploads until reviewed.
* Every receipt snapshots both the requested stage amount and order total for accurate delayed/retried email.
  Receipt files are evidence submitted by a person, not independent confirmation of the bank transaction.

Migration `0030` adds these fields without altering existing payment requests (default purpose `full`).

## Snapshot and permissions

The PNG, amount, supplier identity/name, QR and email are snapshotted. Before receipt acceptance, changing
the amount, factory, QR or email invalidates the old request; preparing payment again creates a new link/card.
Previously downloaded PNGs cannot be recalled, so share a replacement card when changing payment details.
After the first receipt, amount corrections alone keep the same link; the page/card show the current order
total, not a calculated outstanding balance. Each receipt snapshots that order total for its own email,
so retrying an old email cannot pick up a later total. Changes of factory, QR or recipient still invalidate access.
Cancelled/received orders block public links; orders already in transit cannot create or submit new payment
requests. Manager roles and existing price permissions are not broadened.

Creating/downloading cards and payment links requires supplier view/manage and purchase view/manage.
Private receipt downloads and payment-state metadata require purchase view; other staff do not see these
attachments. Payment tokens cannot access supplier upload endpoints, and supplier tokens cannot access
payment endpoints. Public payment links cannot read internal comments, customers or other order files.

## Email delivery

The receipt, status and an email-outbox row commit together. SMTP is attempted after commit with a 15-second
timeout. Duplicate uploads do not resend emails. A failed email does not roll back the receipt or status.
The order shows a warning and an explicit retry action. A corrected supplier email can be used on an explicit
manager retry, provided the factory identity has not changed.

`pending` emails can be recovered with `python manage.py send_payment_receipts`. No new scheduler or daemon
is installed. Ambiguous timeouts/disconnects are recorded as `uncertain` and are never retried automatically;
the manager must check delivery before confirming a resend. A stale `sending` record can likewise be retried
explicitly after five minutes. SMTP cannot guarantee exactly-once delivery after a lost acknowledgement.

Pending/failed receipt attachments cannot be deleted before the supplier email is sent.
Cancelling an order blocks pending shipping emails and explicit payment-email retries.

## Deployment and testing

Apply migration `0021`. It adds the payment tables and seeds the new status for existing companies; new
companies receive it through the standard directory setup. Existing production settings are unchanged.
Use the already configured Django mail backend and a reachable HTTPS app/API domain. Localhost links
only work on the development computer. Private storage and antivirus requirements match the supplier portal.

Card fonts are discovered locally (Windows Microsoft YaHei, Linux Noto Sans CJK/DejaVu); `PAYMENT_CARD_FONT`
can point at a trusted installed font. Chinese factory names require a CJK font. The PNG generator never
fetches arbitrary URLs or generates/replaces a factory QR. It preserves the entire uploaded QR image.

Tests: `python manage.py test supplier_orders.test_payment_portal`. Test mail uses Django's locmem backend;
the antivirus is mocked. Validate real SMTP/scanning and the WeChat browser on the deployed domain separately.
