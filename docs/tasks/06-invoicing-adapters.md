# 06 — Invoicing adapters

**Goal:** Connect the invoicing example to Probelauf through the public adapter API.

**Depends on:** 03, 05

## Scope

`examples/invoicing/src/invoicing_example/probelauf_adapter.py`. It imports only from `probelauf` (the public API).

### `InvoicingEnvironment`

| Method | Behaviour |
|---|---|
| `setup()` | creates a temp DB file and schema, starts `invoicing-server` as a subprocess on a free port, waits until it's reachable |
| `reset(scenario)` | `clear` → `seed(scenario.fixtures)` → `set_clock(scenario.clock)` |
| `mcp_servers()` | `[McpServer("invoicing", "http://127.0.0.1:<port>/mcp")]` |
| `snapshot()` | all domain tables plus `outbox`, rows sorted by primary key. Excludes `outbox.id`; keeps `created_at`, since it comes from the frozen clock. |
| `version()` | `git rev-parse HEAD` for `examples/invoicing/`, plus `-dirty` if there are uncommitted changes there; `"unknown"` outside git |
| `teardown()` | stops the server, deletes the temp DB; safe to call twice |

### `InvoicingAgent`

Wraps `run_agent` and converts `Step` → `ToolCall`. It uses the first server from `mcp_servers`.

### Factories and project files

- `make_environment() -> InvoicingEnvironment` and `make_agent(config: dict) -> InvoicingAgent`
- `examples/invoicing/.probelauf/probelauf.toml` pointing at both factories
- `examples/invoicing/.probelauf/scenarios/invoice-payment-check-001.yaml`, the CONCEPT-CORE example

Extend the README with "Running with Probelauf".

## Out of scope

Parallel environments, Docker.

## Done when

An e2e test (`pytest -m e2e`, needs a model) does the following:
- calls `setup`, `reset` with the scenario, `send`, `snapshot` and `teardown`
- asserts that a reply exists, that `get_invoices` was called, and that the snapshot equals the seeded fixtures

A non-e2e test checks that `reset` really clears the state left by a previous scenario.
