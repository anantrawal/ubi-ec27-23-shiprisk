# ADR-001: Frontend Framework – React (Vite) over Angular

**Date:** 2026-12-06
**Status:** Accepted

## Context
The assignment requires a React or Angular SPA. We need a framework that supports fast
development, has a mature ecosystem for charts and routing, and is widely understood.

## Decision
We chose **React with Vite** as the build tool.

## Alternatives Considered
| Option | Pros | Cons |
|---|---|---|
| React + Vite | Fast HMR, huge ecosystem, flexible | Requires manual structure decisions |
| Angular | Opinionated structure, built-in DI | Steeper learning curve, slower builds |

## Rationale
- Vite provides near-instant hot module replacement during development
- React's component model maps naturally to the dashboard/detail/approval screens
- Recharts integrates cleanly with React for the lane analytics charts
- Wider community support for FastAPI + React combinations

## Consequences
- We must enforce structure ourselves (folder layout defined in project setup)
- ESLint + Prettier configured for code quality
