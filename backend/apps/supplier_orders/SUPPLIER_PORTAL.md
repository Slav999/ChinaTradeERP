# Supplier portal

Payment cards and separate receipt links are documented in [PAYMENTS.md](PAYMENTS.md).

## Local use

Apply `python manage.py migrate supplier_orders`. Open a saved supplier order and choose
**Links → Supplier link** in the header. Clicking immediately creates/reuses the link,
copies it, and shows the existing toast. There is no dialog. Files contains attachments only, with a supplier-source note on external uploads.
The Links button is disabled for closing statuses. A user needs both `orders.supplier.view` and
`orders.supplier.manage` to copy a link. Repeated copies preserve the active link. Explicit
API replacement (`POST {"replace": true}`) or deletion revokes the old link.

The initial supplier-order email and its attached PDF include this same supplier form URL. Existing
capabilities are reused; a link is created if none exists. Payment receipt emails use the same URL helper.
The PDF contains both readable URL text and a clickable link annotation. Closed orders do not get a new
upload capability. `FRONTEND_URL` must be publicly reachable when emailing external factories.

The public page accepts a proforma (PDF/XLSX/XLS/PNG/JPEG, at most 5 MB), optional
proforma amount, tracking number and actual shipment date (required whenever a track is entered). A submitted amount updates
the order amount even when it was already populated, without changing status. Each change
is logged with its previous value and supplier source. Staff price-edit permissions still apply
to staff API requests. Repeated identical amounts do not create duplicate notices. New tracking numbers are
appended with spaces, case-insensitive duplicates are ignored, and each track remains
searchable. The aggregate field is text rather than a 200-character column. Prior submissions
and tracking history prevent repeats from restoring tracks a manager removed/corrected.

All supplier orders, including sample/trip orders, default to `awaiting_proforma`. Explicit manager-selected
statuses are preserved. The same initial-status selection is used when generating supplier orders from
a customer order. Uploading a proforma file changes only `new` / `awaiting_proforma` to `proforma_received`.
An amount-only submission does not advance the status; a later proforma cannot move an order backwards
from payment, production or shipping. The transition is recorded in history and in the submission notice.
The manager reviews the document and selects `payment_pending` manually. Existing matching legacy
status rows are adopted without changing their IDs, names, translations or colours (missing translations
are filled). Standard names/colours remain editable in company settings; automation uses stable codes.
Manager edits replace the track field as requested; unrelated frontend edits omit unchanged
amount/track/date fields. Both public and staff writes lock the current order before saving.
Tracking without an actual shipment date is rejected; date alone without a tracking number is also rejected.
With tracking, the supplier must explicitly choose full or partial shipment; no answer is preselected.
Full shipment changes only `in_production` / `awaiting_shipment` to `shipped` and closes payment links.
Partial shipments retain the current status. Earlier or later statuses are never changed by this action.
Repeating the same confirmation is a no-op. A prior partial submission can later be explicitly confirmed
as full with its existing track, provided the track has not been removed and a later manual status edit
does not take precedence. New partial/full data is recorded in the submission and procurement notice.
No upload-date fallback is used. The order's existing or manually edited/cleared shipment date is preserved,
while the actual date supplied for each new tracking submission remains in its submission record.
Payment date and order-line data are not changed. Amount/track inputs show a supplier-source tooltip
when their latest recorded change came from the supplier; a manual change resets that provenance.

The order creator receives an in-app notice, provided they still have
supplier view + manage permissions. Fallback is the eligible link creator, then active
procurement staff. There is no separate assignee field in the existing order model.
Notices use the existing notification centre, polled every 30 seconds. Company memberships,
disabled staff and read/hidden state are respected. Read-only supplier viewers can inspect
received data but are not notified. Amount visibility follows `pricing.purchase.view`.

## File security

Uploads are validated, scanned synchronously, and stored in `backend/private_supplier_files`,
outside MEDIA_ROOT. Images are decoded and re-encoded, stripping metadata/appended bytes.
XLSX containers have size/count/expansion limits and reject macros/external relationships.
Legacy XLS and PDF have signature checks plus antivirus scanning. Antivirus does not
guarantee a document is harmless; downloaded office files must still be opened cautiously.

Scanner discovery: `SUPPLIER_UPLOAD_SCAN_COMMAND` (Django setting or JSON argv environment
variable), otherwise local `clamscan`, otherwise installed Windows Defender. An example
for a Linux deployment is:

```text
SUPPLIER_UPLOAD_SCAN_COMMAND=["/usr/bin/clamscan","--no-summary","--alert-encrypted=yes"]
```

The server-generated temporary file path is appended to argv. No shell is used. Configure
only a trusted scanner that exits 0 exclusively for clean files. Errors, timeout or unavailable
scanner reject the upload; there is no bypass. The supplier can submit tracking separately.
Downloads require a staff session, same-company order access, and use attachment disposition,
octet-stream MIME, no-store and nosniff. The public link cannot download uploaded files.

## Capability and deployment boundary

The URL fragment contains a 256-bit server-keyed HMAC secret, passed to the public API via the
Authorization header. It is not a query/path parameter. The public API ignores staff
sessions and rejects fields outside its explicit allowlist. Never log Authorization headers.
Anyone who receives a forwarded link can submit limited data for that order; this does not
verify supplier identity. Managers must verify proforma amounts and shipment details.
Only token hashes are persisted; the server can reconstruct active tokens from the link's
identity/timestamp using the Django secret key. Legacy random links are replaced once when
first copied, because their original bearer token cannot be reconstructed.

Links have no calendar expiry. Codes `received` / `cancelled` and custom statuses marked
`closes_supplier_access` block access. Saving an order in a closing status permanently
revokes its links. Reopening requires a fresh link. Public requests recheck the status.

There are IP and token request limits, 100 submissions/order and 20 supplier files/order.
Idempotency UUIDs prevent retry duplicates. Writes and link revocation lock the order first.
Configure a shared Django cache for consistent throttling across multiple worker processes;
also enforce request-size/rate limits at the reverse proxy. Cache throttles alone are not
a complete denial-of-service defence.

For external use, serve the app/API over HTTPS on a reachable domain, with correct SPA
fallback for `/supplier-upload`, allowed hosts/origins and protected private storage. A
localhost URL works only on the development machine. Frontend supports `VITE_API_BASE_URL`
(default preserves the current localhost API) and optional `VITE_PUBLIC_APP_URL` for the
shareable app origin. Do not expose the Django development server or private storage as
public static files. Production settings are not changed by this feature.

## Tests

```text
python manage.py test supplier_orders.test_supplier_portal supplier_orders.tests customer_orders.tests warehouse.tests
```

Portal tests use a mocked antivirus and temporary private storage. Test the configured
real scanner separately. Verify mobile layout and the actual WeChat browser on the
deployed domain before distributing links to suppliers.
