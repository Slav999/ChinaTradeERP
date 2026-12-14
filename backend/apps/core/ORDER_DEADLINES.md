# Order deadlines

Run `python backend/manage.py check_order_deadlines --watch` alongside the backend.
The worker checks every five minutes (override with `--interval`). A server scheduler
can instead invoke `python backend/manage.py check_order_deadlines` periodically.
This worker must be started again after a machine restart, or managed by the hosting
service. No production settings or system scheduler configuration is changed here.

The notification feed also performs a cached reconciliation, so a missed worker run
does not prevent a logged-in manager from seeing current deadlines.

Rules use the company's existing stock timezone. Production reminders: D-2, D-1, D;
production and receipt delays: D+2. Receipt check: once during D-7 through D.
Linked proformas: after 72 hours since entering `proforma_received`. On migration,
known status transitions come from history; unknown old ages start at rollout time.

Full shipment ends production reminders. Full receipt, receipt date, cancellation
or a supplier-closing status ends the applicable reminders. Partial shipment does
not mark the whole order complete. Payment alone does not prove readiness.
Deadline edits, responsibility changes and status changes reconcile existing notices.
Resolved notices remain stored, but are removed from the active notification feed.

Each order/recipient/event has a unique record. Reading and hiding survive polling
and worker restarts. Different reminder thresholds have different keys. A manager
who missed earlier thresholds receives only the currently relevant event.

Recipients are the assigned active manager, then the eligible creator, then an
eligible company administrator. Late events additionally target the linked customer
order's manager. A shared manager gets one notice. Sales-only users are linked to
their customer order and receive no supplier amounts or factory financial details.

The optional supplier-list balance column projects existing completed cash payments
and non-reversed CNY supplier-deposit entries. The `prepaid_balance=1` filter applies
before pagination and requires purchase-price access. It introduces no new payment
documents and makes no changes to existing payment or deposit processing.

For local Windows development, run `./scripts/start-order-notifications.ps1`.
It launches the worker hidden, writes logs under `backend/runtime/`, and avoids
starting a second copy when its recorded process is still running.

Receipt checks/delays are displayed as one group per recipient, audience, event type
and receipt date. Up to three order numbers are shown. Reading/hiding a group
applies to its active members; navigation filters the full server-side order list
by the exact supplier receipt date, independently of pagination.

Saving a changed responsible employee creates a private assignment notification
for the new manager (except self-assignment). Previous assignments are resolved.
The picker returns at most five active, authorized candidates per name query.

Work notifications prefer the current responsible employee, then the creator and
other eligible procurement staff. An employee on leave is replaced by their active
company substitute only if the substitute has every permission required for that
event (including financial access for payment receipts). Otherwise the original
recipient is retained. Private notebook reminders are never delegated.
The receipt check remains active through D+1; D+2 replaces it with the late event.
The combined feed uses `limit` (1–100) and `offset`, with a complete `unread_count`,
`total_count`, `has_more` and `next_offset`. Loading older pages does not play sounds.
