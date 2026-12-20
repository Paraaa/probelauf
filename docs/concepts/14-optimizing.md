# Optimizing prompts

::: tip Try it first
[Tutorial chapter 10](../tutorial/10-optimize.md) runs an optimization on the invoicing example, step by step.
:::

A benchmark tells you what a change broke or fixed. It can also find the change for you: `probelauf optimize` rewrites the agent's **system prompt** and **tool descriptions**, measures every candidate on the benchmark, and proposes the best one as a new agent config. You review it and decide whether to adopt it.

```bash
uv run probelauf optimize -c baseline -b v1
```

## Training and test set

An optimizer that is judged on the scenarios it learns from will fit those scenarios: it writes rules for the cases it has seen. So every scenario belongs to one of two sets:

| Set | Used for |
|---|---|
| **training set** (`train`) | measuring candidates; the optimizer sees its failed attempts |
| **test set** (`test`) | judging the best candidate at the end; the optimizer never sees it |

The set is computed from a hash of the scenario id, so a released benchmark stays unchanged and a scenario keeps its set in every benchmark version. Scenarios drafted from the same trace always land in the same set, so a variant of a test scenario never ends up in training. `test_share` under [`[optimize]`](09-project-setup.md#probelauf-toml) sets the expected share of the test set (default `0.3`); with few scenarios the actual share varies. If a set is empty, `optimize` stops with an error that names `test_share`.

### How many scenarios

The more, the better, on both sides. The optimizer learns only from what fails on the training set: a weakness that no training scenario touches stays in the prompt. And the test set can only confirm a gain on scenarios where the starting config fails: with a handful of test scenarios that all pass already, it says "nothing lost", not "better". The agent's noise adds to this: with few scenarios and a small k, a candidate can win a round by luck.

As a rough guide, have several scenarios for every behaviour you care about before you optimize, so both sets get some of each, and raise `k` when results are mixed. The tutorial's benchmark of five scenarios, with one in the test set, is enough to see how it works, not to trust a result.

`probelauf run --split train` or `--split test` runs one set by hand. Such a run is marked with its set (`v1 (train)` in `probelauf runs`), is never picked by `config@benchmark`, and is compared only with runs on the same set.

## The loop

```
baseline on the training set
round 1..n:  the optimizer proposes prompts → candidate on the training set
             kept if it passes more and breaks no scenario
if a candidate was kept:  baseline and best candidate on the test set, compared
                          → configs/<config>-optimized.yaml
```

A candidate replaces the best so far only if all of these hold:

- it passes a larger share of its attempts (success rate),
- it breaks no scenario: none that passed every repeat now fails every repeat ([`broke`](08-comparing-runs.md#classifying-each-scenario)),
- at most 10 % of its attempts are errors.

Each round starts from the best prompts so far. A proposal that can't be used (invalid reply, unknown tool, empty description) skips its round, as does a failing optimizer model; a proposal that changes nothing isn't run.

The final comparison on the test set is the answer to the question that matters: **does the improvement hold on scenarios the optimizer never saw?** If the candidate passes less of the test set than the baseline, the report warns that it probably fits the training set only.

## What changes, and where

The prompts live in the agent config, under the keys `[optimize]` names:

| Setting | Default | The key of |
|---|---|---|
| `system_prompt_field` | `"system_prompt"` | the system prompt |
| `tool_descriptions_field` | `"tool_description_overrides"` | a mapping from tool name to the description the agent shows the model instead of the server's; `""` if your agent can't override descriptions |

Tool descriptions are changed **as overrides in the config**, not in your system: the agent shows the model the config's text instead of what the MCP server says. That keeps the system under test untouched, and only descriptions that differ from the server's are written. The current descriptions come from [`describe()`](12-drafting.md#what-the-environment-must-provide); an environment without it, or `tool_descriptions_field = ""`, optimizes the system prompt only.

To support overrides in your own agent, read the mapping from the config and replace the description of each named tool before you pass the tool list to the model. The invoicing example does it in `_openai_tools`.

::: tip Adopting better descriptions
A better tool description helps every agent that uses the server, not only this config. Once you've adopted one, carry it into the server's code and remove the override.
:::

## The result

```
.probelauf/
  configs/baseline-optimized.yaml      the best candidate, for you to review
  optimizations/<id>/round-1.yaml      every candidate config
  optimizations/<id>/report.json       the report, as `-f json` prints it
  runs/<run-id>/                       every run, marked with its set
```

The proposed config is the starting config with the new prompts; every other key stays as it was. It starts with a comment naming the optimization. Nothing else in the project changes: adopting the config, carrying descriptions into the server, or deleting it is up to you. `optimize` refuses to start if the output config exists; `--out NAME` chooses another name.

The report lists every round with its success rate on the training set and why it was kept or not, then the comparison of baseline and best candidate on the test set: success rate, forbidden calls, metrics, and the scenarios that broke. The runs are ordinary runs: `probelauf show RUN --failed` opens what went wrong in a round.

To see the starting config, the best candidate and any other config on every scenario at once, put their runs in one table; the runs on the two sets share a column per config:

```bash
uv run probelauf table baseline@v1 <run ids of the optimization>
```

`optimizations/` is gitignored, like `runs/`. Ctrl-C stops the optimization; the report then lists the rounds done so far, and no config is written.

## The built-in optimizer

Without other settings, `optimize` asks a model to rewrite the prompts. It reads the current prompts, the tools with their input schemas, the success rate, up to 12 failed attempts of the training set (one per scenario first: the user message, the tool calls with results, the reply and the failed checks), and the earlier rounds with their outcome. It replies with an analysis, the complete new system prompt and the tool descriptions it changes. This is reflection on failures, as in GEPA [[GEPA]](https://arxiv.org/abs/2507.19457), with one candidate per round.

Its prompt tells it to write general rules: never name the ids, names or amounts of the failed attempts, since the prompts are judged on scenarios it doesn't see. The failed attempts are shown without scenario ids.

It uses its own endpoint, `PROBELAUF_OPTIMIZER_MODEL`, `_BASE_URL` and `_API_KEY`, see [Environment variables](09-project-setup.md#environment-variables-and-env). Use a strong model: rewriting a prompt from failures is harder than following one.

### On Claude Code

If you have Claude Code installed and logged in, you can also use it as the optimizer's model, with no endpoint or API key to set up:

```bash
PROBELAUF_OPTIMIZER_BACKEND=claude-code
PROBELAUF_OPTIMIZER_MODEL=sonnet     # optional; a Claude Code model alias or name, default sonnet
```

Probelauf then runs `claude -p` once per round, headless, with the reply's JSON schema. Claude gets no tools, MCP servers or skills and runs in an empty temporary folder, so it sees only the optimizer's prompt and never your scenarios or the test set. `run.json` and the report name the model as `claude-code/sonnet`. Only the optimizer runs on Claude Code; your agent and its model stay as they are, so the agent runs are what an optimization costs.

Claude Code uses your own login; Probelauf never reads or passes credentials. With a Claude subscription, the calls count toward your plan's usage limits. A missing `claude`, a missing login or a reached limit stops the optimization with an error naming the cause.

## Your own optimizer

There are two ways to bring another optimizer.

**Inside Probelauf's loop.** Implement the `Optimizer` protocol and name a factory under `[optimize]`:

```toml
[optimize]
optimizer = "my_optimizer:make_optimizer"   # module:function, no arguments
```

```python
from probelauf import Evaluation, Proposal, RoundResult, ToolSpec


class MyOptimizer:
    @property
    def name(self) -> str:
        return "my-optimizer"

    def propose(
        self, best: Evaluation, history: list[RoundResult], tools: list[ToolSpec]
    ) -> Proposal:
        # best.prompts: the best prompts so far; best.failures: what failed on the training set
        ...
```

The loop, the acceptance rule, the test set and the report stay the same.

**With a loop of its own.** An optimizer such as GEPA or DSPy runs its own search and needs only a metric. `Evaluator` is that metric: it sets up the environment once and runs any prompts on either set.

```python
from probelauf import Evaluator, load_project

with Evaluator(load_project("."), "baseline", "v1", k=3) as evaluator:
    def score(prompts) -> float:
        result = evaluator.evaluate(prompts, "train", "candidate")
        return result.success_rate or 0.0
    # hand `score`, evaluator.prompts and the failures to your optimizer
```

Each `evaluate` is a normal run in `runs/`, so `probelauf compare` works on what it produced. Keep the test set for the end, as `optimize` does.

## Cost

An optimization makes `rounds + 1` runs on the training set and two on the test set, each with `k` repeats. With 16 scenarios, `k = 3` and 5 rounds that is about 230 agent turns, plus one optimizer request per round. Start with `--rounds 2 -k 1` to see whether the optimizer finds anything at all.

The code behind this page: [Architecture](../architecture.md#optimizing-prompts). Why it works this way is recorded in [Decisions](../decisions.md#optimizing-prompts).
