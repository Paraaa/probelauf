# Project setup

A **Probelauf project** is a `.probelauf/` folder at the root of the system you test. Everything Probelauf owns lives there, apart from your system's own code, much like `.github/`.

```
your-system/
├── src/ ...                      your system and agent (no Probelauf imports in the agent)
├── .env                          API keys, if a model needs one (gitignored)
└── .probelauf/
    ├── probelauf.toml            adapters, run settings and models
    ├── scenarios/                scenario YAML files              (commit)
    ├── configs/                  agent config YAML files          (commit)
    ├── benchmarks/               released benchmark manifests     (commit)
    ├── runs/                     run results                      (gitignored)
    └── optimizations/            optimizer reports                (gitignored)
```

`probelauf init [PATH]` creates the folder with a `probelauf.toml`, a `baseline` config, empty `scenarios/` and `traces/` folders, the adapters to fill in in `probelauf_adapters.py` and a `.gitignore` for `runs/` and `optimizations/`. It refuses to overwrite an existing `.probelauf/`. `probelauf init --example invoicing` (or `ticketing`) instead copies a bundled example system to learn on, see the [tutorial](../tutorial/index.md). `--skills` adds the Claude Code skills to `.claude/skills/`, also in an existing project, see [Claude Code skills](11-integrating.md#claude-code-skills).

If you keep API keys in a `.env` file, we recommend adding it to your project's own `.gitignore` as well:

```
.env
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

[models.extractor]            # optional, see Models below
backend = "claude-code"
model = "haiku"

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
| `models.*` | Optional. Which model reads facts (`extractor`), drafts scenarios (`drafter`) and proposes prompts (`optimizer`), see [Models and API keys](#models-and-api-keys). |
| `pricing."<model>"` | Optional. Price per million `input` and `output` tokens of a model. An attempt whose agent reports [usage](04-agent.md) for that model without a cost gets its cost computed from it. One currency for all models. |

`benchmarks/`, `runs/` and `optimizations/` are always inside `.probelauf/`. Unknown keys are rejected.

::: details Where Probelauf looks for your adapter module

**Factories** are imported by name. Your adapter module can be part of an installed package, a plain file inside `.probelauf/`, or a module in the project folder: both `.probelauf/` and the folder that contains it are put on `sys.path` while the module is imported. So `.probelauf/my_adapters.py` can be referenced as `my_adapters:make_environment`, and `my_shop/probelauf_adapter.py` next to `.probelauf/` as `my_shop.probelauf_adapter:make_environment`, without installing `my_shop`. Probelauf checks that the factories return objects implementing the protocols, and reports clearly if they don't.

:::

## Agent configs

Each file in `configs/` is one agent variant, named after the file: `configs/baseline.yaml` is config `baseline`. Names may contain letters, digits, `.`, `_` and `-`. The content is passed to your agent factory as a dict, and its hash is recorded with every run (see [Agent](04-agent.md)).

## Models and API keys

Probelauf uses a model for three jobs of its own: the **extractor** reads facts out of the agent's replies, the **drafter** turns traces into scenarios, and the **optimizer** proposes better prompts. Each has a table under `[models]` in `probelauf.toml`, so everyone working on the project uses the same models.

By default all three run on your installed [Claude Code](https://code.claude.com/), the extractor with `haiku`, the other two with `sonnet`. Without a `[models]` section, that's what you get. Probelauf starts `claude -p` without tools in an empty folder, so Claude sees only what each job sends it, see [On Claude Code](14-optimizing.md#on-claude-code). The calls count toward your plan's limits.

Any LLM behind an OpenAI-compatible endpoint works instead, including local servers such as LM Studio or Ollama:

```toml
[models.drafter]
backend = "openai"
model = "gpt-5.1"
base_url = "https://api.openai.com/v1"   # default: OpenAI's
api_key_env = "OPENAI_API_KEY"           # the variable that holds the key
```

| Key | Meaning |
|---|---|
| `backend` | `"claude-code"` (default) or `"openai"` for an OpenAI-compatible endpoint. |
| `model` | Model name. For Claude Code an alias such as `haiku`, `sonnet` or `opus`, default `sonnet`. Required for `openai`. |
| `base_url` | The endpoint, for `openai`. |
| `api_key_env` | The name of the environment variable that holds the API key, for `openai`. Without it, Probelauf sends a placeholder, which local servers accept. |

The key itself never goes into `probelauf.toml`. Probelauf reads the variable from the environment or, if it isn't set there, from the nearest `.env` file, searched from the project root (the folder that contains `.probelauf/`) upwards. Probelauf doesn't pass the values in `.env` on to your system. If your agent needs them, it has to read the file itself.

Your adapters read their own settings, for example the agent's model endpoint and key with pydantic-settings from the same `.env`, as the invoicing example's agent does with `OPENAI_BASE_URL` and `OPENAI_API_KEY`. Settings that change the agent's behaviour, such as the model, belong in the agent config, because only the config is hashed. The examples take the model from `AGENT_MODEL` in `.env` for convenience. See [Agent](04-agent.md#agent-configs) for when that's fine.

## Checking a project

```bash
uv run probelauf validate
```

This loads every scenario and config, imports both factories and loads every released benchmark. It reports **all** problems at once: invalid scenarios, duplicate ids, broken configs, factories that don't import. It exits `1` if there are any. Benchmarks whose scenarios have moved on are reported as warnings.
