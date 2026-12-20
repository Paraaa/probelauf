# Project setup

A **Probelauf project** is a `.probelauf/` folder at the root of the system you test. Everything Probelauf owns lives there, apart from your system's own code, much like `.github/`.

```
your-system/
├── src/ ...                      your system and agent (no Probelauf imports in the agent)
├── .env                          model endpoints and keys (gitignored)
└── .probelauf/
    ├── probelauf.toml            adapters and run settings
    ├── scenarios/                scenario YAML files              (commit)
    ├── configs/                  agent config YAML files          (commit)
    ├── benchmarks/               released benchmark manifests     (commit)
    └── runs/                     run results                      (gitignored)
```

`probelauf init [PATH]` creates the folder with a `probelauf.toml`, a `baseline` config, an example scenario, an example trace in `traces/`, adapter templates in `probelauf_adapters.py` and a `.gitignore` for `runs/`. It refuses to overwrite an existing `.probelauf/`. `probelauf init --example invoicing` (or `ticketing`) instead copies a bundled example system to learn on, see the [tutorial](../tutorial/index.md). `--skills` adds the Claude Code skills to `.claude/skills/`, also in an existing project, see [Claude Code skills](11-integrating.md#claude-code-skills).

Add this to your `.gitignore` as well:

```
.env
**/.probelauf/runs/
```

## Finding the project

Commands search **upwards from the current directory** for `.probelauf/probelauf.toml`, the way git finds `.git`. You can run them from anywhere inside your repository. `--project PATH` overrides the search. `PATH` can be the project directory, the `.probelauf/` folder or the `probelauf.toml` file.

A loose `probelauf.toml` outside a `.probelauf/` folder is ignored.

## `probelauf.toml`

```toml
[adapters]
environment = "my_shop.probelauf_adapter:make_environment"
agent       = "my_shop.probelauf_adapter:make_agent"

[run]
k = 3                      # repeats per scenario (default 3)
max_steps_default = 10     # step budget for scenarios without max_steps (default 10)
scenarios_dir = "scenarios"   # default
configs_dir = "configs"       # default

[draft]                       # optional, for `probelauf draft`
traces_dir = "traces"         # traces in Probelauf's JSON format
policy_config = "baseline"

[optimize]                    # optional, for `probelauf optimize`
test_share = 0.3              # expected share of the test set (default 0.3)
rounds = 5                    # candidates per optimization (default 5)

[pricing."gpt-5.1"]           # optional, per model the agent reports in its usage
input = 1.25                  # per million input tokens
output = 10.0                 # per million output tokens
```

| Key | Meaning |
|---|---|
| `adapters.environment` | `module:function` that returns your environment adapter. Called with no arguments. |
| `adapters.agent` | `module:function` that takes the agent config as a dict and returns your agent adapter. |
| `adapters.traces` | Optional. `module:function` that returns a `TraceSource`, which reads your production traces in your own format. Only needed for drafting scenarios, and only if you don't use `draft.traces_dir`, see [Drafting from traces](12-drafting.md). |
| `draft.*` | Optional. Settings for drafting: `traces_dir` (traces in the built-in format, relative to `.probelauf/`), `policy_config` and more, see [Drafting from traces](12-drafting.md#settings). |
| `run.k` | Default repeats per scenario, overridden by `-k`. |
| `run.max_steps_default` | Tool call budget for scenarios that don't set `expected.max_steps`. |
| `run.scenarios_dir`, `run.configs_dir` | Relative to `.probelauf/`. |
| `optimize.*` | Optional. Settings for optimizing prompts: `test_share`, `rounds`, the config keys `system_prompt_field` and `tool_descriptions_field`, and `optimizer` (a factory for your own), see [Optimizing prompts](14-optimizing.md). |
| `pricing."<model>"` | Optional. Price per million `input` and `output` tokens of a model. An attempt whose agent reports [usage](04-agent.md) for that model without a cost gets its cost computed from it. One currency for all models. |

`benchmarks/`, `runs/` and `optimizations/` are always inside `.probelauf/`. Unknown keys are rejected.

::: details Where Probelauf looks for your adapter module

**Factories** are imported by name. Your adapter module can be part of an installed package, a plain file inside `.probelauf/`, or a module in the project folder: both `.probelauf/` and the folder that contains it are put on `sys.path` while the module is imported. So `.probelauf/my_adapters.py` can be referenced as `my_adapters:make_environment`, and `my_shop/probelauf_adapter.py` next to `.probelauf/` as `my_shop.probelauf_adapter:make_environment`, without installing `my_shop`. Probelauf checks that the factories return objects implementing the protocols, and reports clearly if they don't.

:::

## Agent configs

Each file in `configs/` is one agent variant, named after the file: `configs/baseline.yaml` is config `baseline`. Names may contain letters, digits, `.`, `_` and `-`. The content is passed to your agent factory as a dict, and its hash is recorded with every run (see [Agent](04-agent.md)).

## Environment variables and `.env`

Probelauf reads its model endpoints from environment variables and from the nearest `.env` file, searched from the project root (the folder that contains `.probelauf/`) upwards. A variable set in the environment wins over the same one in `.env`, and an empty value counts as unset. Each endpoint is validated when it's needed: a missing model or an invalid URL stops the command with one line that names the variable.

| Variable | Used by |
|---|---|
| `PROBELAUF_EXTRACTOR_BACKEND` | fact extraction: `openai` (default) or `claude-code`, as for the optimizer |
| `PROBELAUF_EXTRACTOR_MODEL` | fact extraction: model name. Required for scenarios with `answer_facts`, unless the backend is `claude-code` (then a Claude Code model alias, default `sonnet`). |
| `PROBELAUF_EXTRACTOR_BASE_URL` | fact extraction: OpenAI-compatible endpoint, e.g. `http://127.0.0.1:1234/v1` |
| `PROBELAUF_EXTRACTOR_API_KEY` | fact extraction: API key (any value for local servers) |
| `PROBELAUF_DRAFTER_BACKEND` | drafting: `openai` (default) or `claude-code`, as for the optimizer |
| `PROBELAUF_DRAFTER_MODEL` | drafting: model name. Required for `probelauf draft`, unless the backend is `claude-code` (then a Claude Code model alias, default `sonnet`). |
| `PROBELAUF_DRAFTER_BASE_URL` | drafting: OpenAI-compatible endpoint |
| `PROBELAUF_DRAFTER_API_KEY` | drafting: API key |
| `PROBELAUF_OPTIMIZER_BACKEND` | optimizing: `openai` (default) for an OpenAI-compatible endpoint, or `claude-code` to use your installed Claude Code, see [The built-in optimizer](14-optimizing.md#on-claude-code) |
| `PROBELAUF_OPTIMIZER_MODEL` | optimizing: model name. Required for `probelauf optimize` with the built-in optimizer, unless the backend is `claude-code` (then a Claude Code model alias, default `sonnet`). |
| `PROBELAUF_OPTIMIZER_BASE_URL` | optimizing: OpenAI-compatible endpoint |
| `PROBELAUF_OPTIMIZER_API_KEY` | optimizing: API key |
| anything your agent or system needs | your adapters, not Probelauf itself; e.g. the agent's model endpoint and key |

Probelauf only reads `.env`; it doesn't load it into the process environment. Your adapters read their own settings, for example with pydantic-settings from the same `.env`, as the invoicing example's agent does with `OPENAI_BASE_URL` and `OPENAI_API_KEY`. Keeping them in one file is convenient: one file configures a whole run. Settings that change the agent's behaviour, such as the model, belong in the agent config, because only the config is hashed. The examples take the model from `AGENT_MODEL` in `.env` for convenience; see [Agent](04-agent.md#agent-configs) for when that's fine. Any OpenAI-compatible server works for the extractor, including local ones such as LM Studio or Ollama.

## Checking a project

```bash
uv run probelauf validate
```

This loads every scenario and config, imports both factories and loads every released benchmark. It reports **all** problems at once: invalid scenarios, duplicate ids, broken configs, factories that don't import. It exits `1` if there are any. Benchmarks whose scenarios have moved on are reported as warnings.

The code behind this page: [Architecture](../architecture.md#project-setup).
