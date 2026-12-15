# Logistics upload v1

Staff: supplier order → Links → Logistics link. Requires supplier view/manage and purchase-price view (company roles).
The URL is scoped to the company, not to the order where it was copied: a waybill can contain tracks for several orders.
All eligible managers in the company copy the same stable link. Older manager-specific URLs remain valid aliases to the same company data: waybills and duplicate requests are resolved company-wide. Imports through all aliases share a company lock. Tokens use a separate HMAC namespace, travel in the URL fragment and in `Authorization: Logistics …`; no staff session is accepted by the public form. Notifications go to eligible active procurement staff in the company, not only the original link creator.

Public form supports Russian, English and Chinese. It accepts a waybill number, actual China departure date, and one file:

* `tracks`: XLSX, first sheet / first column only, text cells, optional translated header. Downloadable template. 500 unique tracks / 1000 rows / 5 MB; other columns ignored. No formula execution, macros or external workbook links. Entire upload checked with existing signature/archive bounds and antivirus (unavailable scanner fails closed).
* `invoice`: PDF / XLSX / XLS / PNG / JPEG, 5 MB. Same waybill and original departure date; requires a previous tracks upload. Later invoices never reapply order changes.

Only complete normalized track equality is used, within the company and ordinary supplier orders. A shared track matches every order containing it. Closed orders are skipped. A matched order gets shipping_code (waybill numbers), china_exit_date and planned_receipt_date (exit date + existing company stock_delivery_lead_days). Factory shipment_date remains unchanged. Customer receipt dates use the existing sync service.

Any working status becomes `departed_china` when all current order tracks have appeared in associated batches (including earlier batches). Partial shipments preserve the current status; cancelled, received and explicitly closed orders are skipped. Already departed orders are not switched again. Transitions are recorded in history and procurement notifications. The migrations map existing Shipped / Departed from China statuses without creating a duplicate named status. New companies get both standard statuses.

A factory's latest explicit partial-shipment answer prevents automatic departure even if all currently known tracks match. A later full-shipment answer or a manager's later manual transition to `shipped` clears this restriction. This avoids treating the first known parcel as the entire factory order. Existing order statuses never move backwards automatically.

One private file is stored per upload, linked through its batch to all matched orders. No per-order byte copies. File download checks company, order association and procurement/price permissions. Notifications show the waybill and unknown tracks only, with number copying and authenticated original-file download even when no orders matched. Partial/closed processing results remain stored internally. Read / hide / read-all use the existing notification center.

Waybill lookup ignores letter case; legacy ambiguous case variants are rejected rather than guessed.

The same request UUID is idempotent. Re-uploading a tracking list with a new request UUID reruns matching without storing another file. It can find tracks added later and apply previously skipped status transitions, including batches imported under the old status rule. Already associated orders keep their existing dates and waybill; each order's status is applied at most once per batch, so subsequent manual corrections are preserved. Processing results refresh the existing notification only when they change. Invoice uploads never trigger rematching. Changed tracks/date under an existing waybill are rejected for manual review; files are not silently replaced. Failed transactions remove newly stored files. Original upload files remain immutable; shared files are not deleted from an individual order.

Local checks:

```
python backend/manage.py migrate
python backend/manage.py test supplier_orders.test_supplier_portal supplier_orders.test_payment_portal supplier_orders.test_logistics_portal customer_orders.test_planned_receipt
```

Deployment prerequisites are unchanged: HTTPS, private storage outside public media, working antivirus, shared throttling cache and reverse-proxy upload/request limits. No production settings are changed by this feature.

## Known v1 limits

* Later invoices require the original departure date again; date/list corrections are handled manually, not by silently replacing a waybill.
* Multiple parcels have a single order-level exit/receipt date (latest associated departure + configured days). There is no per-parcel arrival screen or automatic parsing of weight/cost from invoices.
* Joined waybill numbers use the existing shipping_code field (100 characters). Imports that exceed it fail atomically; no identifiers are truncated.
* This is a bearer capability, not verified logistics identity; sharing the link shares its restricted write access. Public users cannot browse order matches, prices or stored documents.
