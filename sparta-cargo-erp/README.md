# Sparta Cargo ERP

A small air cargo management module for **Odoo 20**, built as a learning and portfolio
project. It manages air freight shipments, prices them by chargeable weight, creates
Sales quotations, and sends shipment data to a **simulated** Priority ERP REST API.

This is an MVP for local development. It is not production-ready.

## Features

- **Shipments** (`sparta.shipment`): customer, route, schedule, pieces, weight and dimensions.
- **Automatic references** `SPT-00001`, `SPT-00002`, ... from a native `ir.sequence`.
  References are unique (database constraint) and are not copied when a shipment is duplicated.
- **Weights**: volumetric weight `L x W x H x pieces / 6000` and chargeable weight
  `max(gross, volumetric)`, stored computed fields.
- **Pricing**: rate per kg, fuel surcharge %, handling fee, base freight cost and total
  cost, as Odoo monetary fields in the company currency.
- **Workflow**: Draft → Quoted → Booked → Departed → Arrived → Completed, with
  Cancel allowed from Draft, Quoted and Booked. Transitions are validated on the server.
- **Sales integration**: "Create Quotation" creates a `sale.order` for the shipment
  customer with an "Air Freight Service" line at the shipment total. One active quotation
  per shipment. Smart button on the shipment, shipment field on the sales order.
- **Mock Priority ERP sync**: "Sync to Priority" posts the shipment as JSON, stores the
  returned Priority ID, sync status, last sync time and last error.
- **Validation**: positive weight, pieces and dimensions; case-insensitive
  origin/destination check; arrival after departure; non-negative pricing.
- **Access rights**: internal users can create, read and update shipments, and delete
  only draft shipments (Odoo 20 `ir.access` with a domain).
- **Tests**: 19 automated tests; external HTTP calls are mocked.
- **SQL examples**: `docs/reporting_queries.sql`.

## Architecture

```
Browser ──HTTP──> web (Odoo 20) ──SQL──> postgres (PostgreSQL)
                      │
                      └──HTTP/JSON──> priority-mock (Python, simulated Priority ERP)
```

| Path | Purpose |
|------|---------|
| `compose.yaml` | Services `web`, `postgres`, `priority-mock` |
| `addons/sparta_freight/models/shipment.py` | Shipment model: fields, computations, constraints, workflow, quotation and sync |
| `addons/sparta_freight/models/sale_order.py` | Adds `shipment_id` to `sale.order` (`_inherit`) |
| `addons/sparta_freight/views/` | List, form and search views, menus, sales order form extension |
| `addons/sparta_freight/data/` | Sequence, service product, Priority URL system parameter |
| `addons/sparta_freight/security/ir.access.csv` | Access rights |
| `addons/sparta_freight/tests/` | Automated tests |
| `mock_services/priority_mock/server.py` | Mock Priority ERP REST API (Python standard library only) |
| `docs/reporting_queries.sql` | PostgreSQL reporting queries |
| `docs/interview-guide.html` | Study guide (Hebrew) |

## Setup (Windows PowerShell)

Requirements: Docker Desktop with Compose v2, free ports `8069`, `5433` and `8000`.

Run all commands from the folder that contains `compose.yaml`.

1. Create the local environment file once, then set a local password in it
   (`ODOO_PASSWORD` and `POSTGRES_PASSWORD` must match):

   ```powershell
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   notepad .env
   ```

   `.env` is ignored by Git. Compose reads it for every `up` command; without it the
   containers are created with empty database credentials.

2. Start the services:

   ```powershell
   docker compose up -d
   docker compose ps
   ```

3. Open http://localhost:8069. If the database `sparta_dev` is not yet an Odoo database,
   create it from the database manager and install **Sparta Freight Management** from Apps
   (this also installs Sales).

### Upgrade the module after code changes

Python changes need a restart; changes to fields, XML or data files need a module upgrade.

```powershell
docker compose exec -T web sh -c 'odoo -d sparta_dev -u sparta_freight --stop-after-init --no-http --db_host $HOST --db_user $USER --db_password $PASSWORD'
docker compose restart web
```

The `$HOST`, `$USER` and `$PASSWORD` variables are expanded inside the container from its
own environment (single quotes stop PowerShell from expanding them).

### Run the tests

Tests run in a separate database, `sparta_test`, so they do not consume `sparta_dev`
sequence numbers. The first run creates it with `-i`; later runs use `-u`:

```powershell
docker compose exec -T web sh -c 'odoo -d sparta_test -i sparta_freight --test-tags /sparta_freight --stop-after-init --http-port 8070 --db_host $HOST --db_user $USER --db_password $PASSWORD'
docker compose exec -T web sh -c 'odoo -d sparta_test -u sparta_freight --test-tags /sparta_freight --stop-after-init --http-port 8070 --db_host $HOST --db_user $USER --db_password $PASSWORD'
```

Look for `0 failed, 0 error(s) of 19 tests` in the output. `--http-port 8070` avoids a
port clash with the running server.

### Reporting queries

```powershell
Get-Content docs/reporting_queries.sql | docker compose exec -T postgres psql -U odoo -d sparta_dev
```

## Mock Priority ERP integration

**Priority ERP is simulated.** `mock_services/priority_mock/server.py` is a small (under 100 lines)
Python HTTP server that stores data in memory. It does not connect to, or imitate the
real API format of, a Priority installation.

| Method | Path | Result |
|--------|------|--------|
| `POST` | `/api/shipments` | `201` new record, `200` existing record updated, `400` invalid JSON, `422` missing fields |
| `GET`  | `/api/shipments` | `200` list of received shipments |

- **Idempotency**: the Odoo reference (`SPT-00001`) is the business key. Sending the
  same shipment again updates the same Priority record and returns the same `priority_id`,
  so repeated clicks do not create duplicates.
- **Odoo side** (`action_sync_priority`): `requests.post(..., json=payload, timeout=10)`,
  `raise_for_status()`, then store `priority_external_id`, `priority_sync_status`,
  `priority_last_sync`. Connection errors, timeouts, HTTP errors and invalid responses
  set the status to *Failed* and store the error text; shipment data is not changed.
  Results are logged with Python `logging`.
- **URL**: system parameter `sparta_freight.priority_api_url`
  (default `http://priority-mock:8000`, the Compose service name).
- **No authentication** is implemented in the mock; a real integration would use a
  token or API key stored outside the code.

Try it:

```powershell
# Watch requests arriving at the mock
docker compose logs -f priority-mock
# List what the mock has received
Invoke-RestMethod http://localhost:8000/api/shipments
# Simulate an outage, click "Sync to Priority" in Odoo, then start it again
docker compose stop priority-mock
docker compose start priority-mock
```

## Technical decisions

- **One workflow field.** The original model had two overlapping fields, `state`
  (draft / in transit / delivered) and `status` (the full lifecycle). `status` already
  held the required lifecycle, so it was kept as the single workflow field and `state`
  was removed. Note: on upgrade Odoo drops the database column of a removed field.
- **Transitions are validated in `write()`**, so the rule applies to buttons, imports
  and RPC calls alike. The allowed moves are a plain dictionary in `shipment.py`.
- **Field name `depature_date`** keeps its original spelling to avoid a database column
  rename.
- **Single currency.** Prices use the company currency. Quotations do not convert
  between currencies.
- **Sync errors are stored, not raised.** Raising would roll back the transaction and
  lose the *Failed* status.

## Known limitations

- The mock Priority service keeps data in memory only and has no authentication.
- Synchronization is manual (button); there is no retry or scheduled job.
- A shipment is not marked as "changed since last sync" when edited after a sync.
- Shipments created before the dimension fields became required may have empty
  dimensions; Odoo cannot add `NOT NULL` to those columns until the records are fixed.
- No multi-company rules, no invoicing, no tariff tables.

## Common commands

```powershell
docker compose ps                 # service status
docker compose logs -f web        # Odoo log
docker compose restart web        # restart Odoo after Python changes
docker compose exec postgres psql -U odoo -d sparta_dev   # SQL shell
docker compose down               # stop and remove containers, keep volumes
```

Do not use `docker compose down -v`: it deletes the database volume.
