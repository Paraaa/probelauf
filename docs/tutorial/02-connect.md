# 2. Connect the system

Probelauf runs your agent against your system, so it needs a way to control both. You give it two small objects, and Probelauf calls them in a fixed order:

```
env.setup()                       once per run: start the system
for each scenario, k times:
    env.reset(scenario)           load the scenario's data, freeze its clock
    before = env.snapshot()       read the data
    turn = agent.send(...)        the agent answers, using the system's tools
    after = env.snapshot()        read the data again
    check(scenario, turn, before, after)
env.teardown()                    once: stop the system
```

The **environment** is everything the agent works on. The **agent** is the thing being tested. Probelauf never imports either directly: `probelauf.toml` names two factory functions, and Probelauf calls them. The details are in [Environment](../concepts/03-environment.md) and [Agent](../concepts/04-agent.md). This chapter builds both.

The code on this page is the adapter of the finished example in the repository, [`probelauf_adapter.py`](../../examples/invoicing/src/invoicing_example/probelauf_adapter.py), shown in the order you write it.

## The project file

Create `.probelauf/probelauf.toml`:

```toml
[adapters]
environment = "invoicing_example.probelauf_adapter:make_environment"
agent       = "invoicing_example.probelauf_adapter:make_agent"
```

`invoicing_example.probelauf_adapter:make_environment` means "the function `make_environment` in the module `invoicing_example.probelauf_adapter`". You write that module now, as `invoicing_example/probelauf_adapter.py`, next to the system's code. It doesn't need to be installed: while Probelauf imports adapters, the project folder (the one that contains `.probelauf/`) and `.probelauf/` itself are on the import path.

The adapter is the only part of the system that imports Probelauf. The agent and the server stay as they are.

## Step 1: reset and snapshot

Start `invoicing_example/probelauf_adapter.py` with every import you'll need in this tutorial:

<<< @/../examples/invoicing/src/invoicing_example/probelauf_adapter.py#imports

Then the environment:

<<< @/../examples/invoicing/src/invoicing_example/probelauf_adapter.py#environment

`start_in_background()` and `code_version()` come with the system: they start the server on a fresh database and a free port, and return the version of the code that runs. In your own system, that's whatever starts it for local development.

Three decisions are in here, and you'll make the same ones for your own system:

- **`reset` must give the same world every time.** Clearing and seeding takes milliseconds. Restarting the server would take seconds, per attempt, so it starts once in `setup()`.
- **The clock is part of the world.** Without `set_clock`, a scenario about "the past three months" would pass today and fail next month.
- **The snapshot is what the checks can see.** Whatever isn't in it can't be checked. That's why `outbox` is in it: a reminder the agent shouldn't have sent shows up there.

One more helper, for the outbox: its `id` is an autoincrement counter that no fixture sets, and its `payload` is JSON. The snapshot drops the one and flattens the other, so a check can say `where: {kind: reminder, invoice_id: INV-1043}`. It goes at the end of the file:

<<< @/../examples/invoicing/src/invoicing_example/probelauf_adapter.py#snapshot-row

## Step 2: tell the agent where the tools are

The agent reaches the system through MCP. Add one method to `InvoicingEnvironment`:

<<< @/../examples/invoicing/src/invoicing_example/probelauf_adapter.py#mcp-servers

Now the agent. Its `send` gets the message, the MCP endpoints, a step budget and the conversation so far, and returns the reply with every tool call it made and the tokens it used:

<<< @/../examples/invoicing/src/invoicing_example/probelauf_adapter.py#agent

The agent itself doesn't import Probelauf, and it shouldn't: the adapter translates between the two. Every call has to be in `tool_calls`, including failed ones, because checks like `tools_forbidden` look at them. The `client` parameter is for tests, which pass a stub instead of a real model.

## Step 3: the factories

<<< @/../examples/invoicing/src/invoicing_example/probelauf_adapter.py#factories

`make_agent` gets an **agent config**: one YAML file per variant of your agent. Create `.probelauf/configs/baseline.yaml`:

<<< @/../examples/invoicing/.probelauf/configs/baseline.yaml

Everything that can differ between two versions of your agent belongs in a config: the prompt, the model, the temperature. Probelauf hashes the config and records the hash with every run, so you always know what was tested. The model comes from `AGENT_MODEL` in `.env` unless you set `model:` here. That's convenient while one model runs everything, but the hash doesn't see `.env`: to compare two models, set `model:` in each config.

## Check it

```bash
uv run probelauf validate
```

`validate` imports both factories, checks that they return objects with the right methods, and loads every config. With no scenarios yet, that's all it can check. It reports every problem at once and exits `1` if there is one. A typo in a method name shows up here, not halfway through a run.

To check that the agent itself works, run it once by hand against a demo database:

```bash
uv run python -m invoicing_example.server --db /tmp/invoicing.db --demo &
uv run python -m invoicing_example.agent "Which invoices of Mark Weber are unpaid?"
kill %1
```

It prints every tool call and then the reply. If this fails, fix the agent's model settings in `.env` first.

**Next:** [write a first scenario](03-first-scenario.md).
