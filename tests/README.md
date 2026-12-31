# Tests

Each test suite sits next to the code it tests, so it runs inside that service's container.

| Suite | Folder | Needs |
|---|---|---|
| API, agent and RAG | `backend/tests/` | Backend container |
| Generator, cleaning and scoring | `pipelines/tests/` | Pipeline container |
| End to end: agent and approval | `scripts/agent_check.sh` | Running stack with data |

Run both unit test suites from the project folder: `bash tests/run_all.sh`
