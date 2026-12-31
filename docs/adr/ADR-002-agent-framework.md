# ADR-002: LangGraph for the Mitigation Agent

**Date:** 2026-12-06, revised 2026-12-29 and 2026-12-31
**Status:** Accepted

## Context
The agent must choose between several tools, work in more than one step, stop after a fixed number
of steps, and leave the final decision to a Lead. The model is small (3B), so its output needs checking.

## Decision
A LangGraph state graph: `load_shipment`, `choose_tools`, `run_tools`, `recommend_step`.

- The model chooses from three tools: lane statistics, active disruptions and the playbook. It also writes the search query.
- Code fills in the lane and ports from the shipment record.
- High and critical shipments always get the disruption check and the playbook, even if the model leaves them out.
- Code checks each draft: the action must be allowed for the risk level, the disruption type must be active, and
  figures in days, hours or percent must appear in the evidence. The model gets one retry, then a rule-based draft is used.
- Approval is a separate API call that checks the Lead role. It is not a pause inside the graph.

## Alternatives considered
| Option | Why not |
|---|---|
| Model calls every tool freely (first version) | llama3.2:3b called all four tools at once with placeholder arguments such as "[Insert Lane Code]". |
| Code runs every fact tool; model only decides on the playbook (29 December) | Reliable, but the model did not really choose its tools, which the assignment asks for. |
| Use drafts without checking them | One draft named the wrong disruption type and quoted a figure that did not apply. Another told us to notify a customer when the playbook says monitor only. |
| LangGraph interrupt for approval | A draft may wait for hours. A database row survives a restart; a paused graph needs a checkpointer. |

## Consequences
- The arguments and sources are always real, even with a small model.
- In every trace checked on 31 December, the model chose all three tools. Unit tests cover the cases where it chooses fewer.
- The checks catch specific errors. They do not judge whether the wording is sensible, so a Lead still decides.
- Each step, including who chose the tool and why a draft was rejected, is stored in the trace.
