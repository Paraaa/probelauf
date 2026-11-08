# Probelauf

**Trial runs for your agents before they meet real users.**

Probelauf runs your tool-using agent against versioned, fixture-seeded scenarios, grades the end state deterministically, and tells you per scenario what a change broke or fixed.

Status: core v0.1. See the [documentation](docs/concepts/README.md), the [design decisions](docs/decisions.md) and the [example systems under test](examples/README.md).

```bash
uv sync
uv run probelauf --help
uv run pytest
```
