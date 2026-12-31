# ADR-002: LangGraph for the Mitigation Agent

**Date:** 2026-12-06, revised 2026-12-29
**Status:** Accepted

## Context
The agent must use several tools in more than one step, stop after a fixed number of steps,
and leave the final decision to a Lead.

## Decision
A LangGraph state graph: `gather_facts`, `plan_step`, optional `consult_playbook`, `recommend_step`.

- Code fetches the shipment, lane and disruption facts, using IDs read from the database.
- The model decides whether to search the playbook, writes the query, and writes the recommendation.
- Approval is a separate API call that checks the Lead role. It is not a pause inside the graph.

## Alternatives considered
| Option | Why not |
|---|---|
| Model calls every tool freely (first version) | Tested with llama3.2:3b. It called all four tools at once with placeholder arguments such as "[Insert Lane Code]". |
| LangGraph interrupt for approval | A draft may wait for hours. A database row survives a restart; a paused graph needs a checkpointer. |
| Hand-written loop | Works, but the graph makes the branches explicit and testable. |

## Consequences
- The facts are always real, even with a small model.
- The model has less freedom: it chooses only whether and how to search the playbook.
- Each step is added to a trace stored with the mitigation.
