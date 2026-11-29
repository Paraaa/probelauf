# 8. Next steps

You now know the basics. You've seen the whole loop on a system that was made to be tested:

1. An **adapter** lets Probelauf reset the system, read its data and talk to the agent.
2. **Scenarios** pin down the world and the clock, and say what must be true afterwards.
3. **Runs** repeat each scenario k times, because one pass proves nothing.
4. **Drafting** turns real conversations into scenarios, with ground truth from executed reference calls, and **you** approve each one.
5. A **release** freezes the scenarios, so results stay comparable.
6. **`compare`** tells what a change broke, made worse or fixed, and what is noise.

## Integrate your own system

The next step is to do this for your own agent. Most systems need more work than the invoicing example to become testable: a clock you can freeze, an outbox instead of real emails, a database you can reset. [Part 2](09-integrate.md) practises that on a second example that wasn't built with Probelauf in mind, with the integration skill doing the first draft.

When you're ready for your own system, [Integrating your own system](../concepts/11-integrating.md) is the reference for what to build.

## Read more

- [Writing good scenarios](../concepts/13-writing-scenarios.md): distractors, what to check, and what makes a scenario catch real mistakes.
- [Checks](../concepts/05-checks.md): every check and how values are compared.
- [Comparing runs](../concepts/08-comparing-runs.md): the classes, the metrics and the JSON report.
- [Drafting from traces](../concepts/12-drafting.md): how the cut, the scaffold and the ground truth work.
