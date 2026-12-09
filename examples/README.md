# Examples

Each subfolder is a self-contained **system under test**: a sample MCP server with its own data, an agent that uses it, and the Probelauf adapters that connect the two. The examples are how Probelauf is developed and tested. They also show how to integrate your own system.

Examples integrate only through Probelauf's public API (`from probelauf import ...`), the same way a real system would.

## Examples

| Example | Domain | Exercises | Status |
|---|---|---|---|
| `invoicing/` | Customers and invoices | Read-only lookups, mutations, captured side effects | ready |
| `ticketing/` | Support tickets (helpdesk) | Mutation-heavy, state diffs, nested tool results; integrated with the `probelauf-integrate` skill | ready (drafting from its traces not yet) |
| `medical-advisory/` | Medical advice | Policy-gated answers, refusals, escalation | later |

## Adding an example

1. Create `examples/<name>/` with its own `pyproject.toml`. It becomes a uv workspace member automatically.
2. Write a `README.md`: domain, data model, tools, how to run the server and agent.
3. Build the MCP server with controllable state:
   - reset and seed via the database
   - an injectable clock
   - side effects captured in an outbox instead of executed
4. Build the agent. It must not import `probelauf`.
5. Implement the adapters (`make_environment`, `make_agent`).
6. Create `.probelauf/` with `probelauf.toml` (referencing the adapters), `configs/` (agent configs) and `scenarios/` (YAML scenarios). Everything Probelauf owns stays in that folder.
