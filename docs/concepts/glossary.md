# Glossary

The terms used throughout these pages, in alphabetical order. Each links to the page that explains it in full.

| Term | Meaning |
|---|---|
| **agent config** | One variant of your agent, such as `baseline` or `candidate`: a YAML file in `.probelauf/configs/` with model, prompt, temperature and so on. Its content is opaque to Probelauf and recorded by hash. [Agent](04-agent.md#agent-configs) |
| **agent under test** | Your agent, wrapped in an adapter with one method, `send()`. It answers one message and reports its tool calls. [Agent](04-agent.md) |
| **archetype** | The kind of situation a drafted scenario tests, e.g. `mutation` or `ambiguity`. [Drafting](12-drafting.md#code-first-the-llm-only-for-judgment) |
| **attempt** | One execution of one scenario: reset, agent turn, snapshot, checks. Also called a *repeat*. A run makes k attempts per scenario. [Run](06-run.md) |
| **axes** | The three things that can change between runs: benchmark, agent config and environment. A comparison needs the same benchmark and reports which of the other two changed. [Benchmarks](07-benchmarks.md#the-three-axes-of-a-run) |
| **baseline** | The run you compare against, usually your current production config. [Comparing runs](08-comparing-runs.md) |
| **benchmark** | A released, immutable set of scenarios, such as `v1`, pinned by id, version and content hash. Only runs on the same benchmark can be compared. [Benchmarks](07-benchmarks.md) |
| **broke / fixed** | A scenario that consistently passed in the baseline and consistently fails in the candidate, or the other way round. [Comparing runs](08-comparing-runs.md#classifying-each-scenario) |
| **candidate** | The run with your change, judged against the baseline. [Comparing runs](08-comparing-runs.md) |
| **check** | One deterministic test of an attempt: `answer_facts`, `state_unchanged`, `end_state`, `tools_forbidden` or `max_steps`. An attempt passes only if all its checks pass. [Checks](05-checks.md) |
| **clock** | The frozen "now" of a scenario. The system under test must use it instead of the real time. [Scenario](02-scenario.md#anatomy) |
| **cut** | The point in a trace where a drafted scenario starts testing: the turns before it become the history. [Drafting](12-drafting.md#which-turn-is-tested) |
| **distractor** | A fixture record placed to catch a sloppy agent, e.g. an invoice just outside the asked-for date range. [Writing good scenarios](13-writing-scenarios.md#distractors) |
| **draft** | A scenario proposed by `probelauf draft` from a trace, waiting in `.probelauf/drafts/` for a person to approve or reject it. [Drafting](12-drafting.md#review) |
| **draft run** | A run without `--benchmark`, over the current scenarios. For writing and debugging scenarios. It can't be compared. [Benchmarks](07-benchmarks.md#draft-runs) |
| **environment** | The system the agent works on (MCP servers and the data behind them), wrapped in an adapter that can reset, seed and snapshot it. [Environment](03-environment.md) |
| **`error`** | An attempt where the environment, the agent adapter or a check raised. The error class says which. Never counted as an agent failure. [Run](06-run.md#result-statuses) |
| **extractor** | The one LLM in the checks. It reads the facts out of the agent's free-text reply without seeing the expected values. Code compares them. [Checks](05-checks.md#answer-facts) |
| **fixtures** | The records in the system before the agent starts, table by table. [Scenario](02-scenario.md) |
| **history** | The conversation before the message under test, for multi-turn scenarios. [Scenario](02-scenario.md#multi-turn-conversations) |
| **k** | How many times each scenario is repeated in a run. Default 3. |
| **noise** | A scenario whose results are mixed, e.g. 3/3 → 2/3. It isn't counted as broke or fixed. If its pass share dropped, the report lists it as *worse*. [Comparing runs](08-comparing-runs.md#classifying-each-scenario) |
| **optimization** | A run of `probelauf optimize`: rounds of candidate prompts, each measured on the training set, the best judged on the test set and proposed as a new config. [Optimizing prompts](14-optimizing.md) |
| **outbox** | Where the system under test records side effects (emails, payments) instead of executing them, so they can be checked. [Environment](03-environment.md) |
| **pass^k** | Share of scenarios that passed in *every* repeat. Stricter than the success rate: it measures reliability. [Comparing runs](08-comparing-runs.md#metrics) |
| **policy config** | The agent config whose content defines correct behaviour for drafting. [Drafting](12-drafting.md#the-policy) |
| **reference calls** | The tool calls a correct agent makes, per policy. Drafting runs them against the fixtures to compute the expected outcome. [Drafting](12-drafting.md#ground-truth-by-execution) |
| **release** | `probelauf release NAME`: freezing the current scenarios as a benchmark. [Benchmarks](07-benchmarks.md#releasing) |
| **run** | Every scenario of a benchmark, k times each, with one agent config, stored in `.probelauf/runs/<run-id>/`. [Run](06-run.md) |
| **scenario** | One test case: start state (fixtures, clock), the user message, and what must be true afterwards. [Scenario](02-scenario.md) |
| **snapshot** | The state of the system as `{table: [rows]}`, taken before and after the agent's turn. [Environment](03-environment.md#the-snapshot) |
| **success rate** | Passed attempts divided by valid (non-error) attempts. [Comparing runs](08-comparing-runs.md#metrics) |
| **test set** | The scenarios kept out of an optimizer's sight, to judge its best candidate on. Computed from the scenario id with `test_share`. [Optimizing prompts](14-optimizing.md#training-and-test-set) |
| **trace** | A recorded production conversation, the raw material for drafting. [Drafting](12-drafting.md#traces) |
| **training set** | The scenarios an optimizer measures its candidates on and learns from. [Optimizing prompts](14-optimizing.md#training-and-test-set) |
| **transcript** | Everything that happened in one attempt: messages, tool calls, snapshots, extracted facts. Shown by `probelauf show`. [Run](06-run.md#what-gets-stored) |
| **worse** | A `noise` scenario whose pass share dropped, e.g. 3/3 → 1/3. Listed in the report right after the broke ones. [Comparing runs](08-comparing-runs.md#classifying-each-scenario) |
