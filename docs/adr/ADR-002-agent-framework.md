# ADR-002: Agent Framework – LangGraph over Plain LangChain

**Date:** 2026-12-06
**Status:** Accepted

## Context
The Mitigation Agent must: select tools based on the request, run multi-step reasoning,
enforce a step limit, and pause for human approval before writing consequential actions.
A single LLM call does not satisfy the assignment requirement.

## Decision
We use **LangGraph** for the Mitigation Agent.

## Alternatives Considered
| Option | Pros | Cons |
|---|---|---|
| LangGraph | Stateful graph, built-in human-in-the-loop, step limits | Slightly more setup |
| LangChain AgentExecutor | Simpler API | No native human approval pause; loop control harder |
| Custom loop | Full control | Re-implementing what LangGraph already solves |

## Rationale
- LangGraph's interrupt_before mechanism implements the human approval gate cleanly
- Graph nodes map directly to the agent's workflow steps
- Tool-call trace is captured per node, satisfying AC-13
- Step limit is configurable at graph level, preventing runaway loops

## Consequences
- LangGraph is the dependency; pinned to a specific version in requirements.txt
- Agent state is serialisable JSON stored in the mitigations.tool_trace column
