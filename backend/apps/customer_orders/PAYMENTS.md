# Customer settlements

Payment operations are append-only. `amount` is the signed amount applied to the
order: payments/deposit use increase it; refunds, deposit credits and compensation
payouts decrease it. Reversal rows negate the original operation and retain its
link. Reversal rows cannot themselves be reversed.

For defect compensation, `adjustment_amount` additionally records the positive
agreed reduction in order value. Its reversal has a negative adjustment.
Ordinary payment refunds have zero adjustment: they return a payment without
changing the commercial agreement. Compensation supports bank, cash and customer
deposit; bank payouts require a document. Compensation cannot exceed the current
net paid amount or remaining order value after earlier compensation.

The summary computes:

- original total: existing item and discount calculation, unchanged;
- compensation total: sum of signed adjustments;
- settlement total: max(0, original total minus compensation total);
- net paid: sum of signed operation amounts;
- balance: max(0, settlement total minus net paid).

This records a real later compensation without reversing the original payment or
an earlier overpayment credit, even when that credit was spent on another order.
A compensation credit can be reversed only while the customer deposit has enough
funds. Cash/bank compensation is a recorded payout, not an actual bank transfer.

Each new operation stores its currency, business date, actor, reason and
`order_total_snapshot` at that time. Earlier rows retain a null snapshot; do not
invent historical totals for reports. Future reports must distinguish original
order values, compensation adjustments, real cash flows and internal deposit use.
The existing commercial order total and existing analytics remain unchanged.

Managers with sales-amount access may delete payment attachments and saved PDF
versions. Deleting a file never deletes or reverses its payment, changes the sent
date, or removes the send history. Financial-file deletion is audited separately
and hidden from employees without sales-amount access. Storage cleanup runs after
the metadata and audit transaction commits.

Transactions lock the order then counterparty. Request signatures and UUIDs prevent
duplicate operations; automatically credited overpayments link to their payment
and reverse atomically with it if the credit is still available. Explicitly opting
out of a credit is preserved on refresh and retries.
