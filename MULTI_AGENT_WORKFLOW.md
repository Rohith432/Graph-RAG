# How the agents worked

One orchestrator wrote the shared contracts, assigned tasks, integrated and committed. Specialists worked in parallel.

| Phase | Agents | Rule that mattered |
|---|---|---|
| Research | 8, independent | Evidence level on every claim; no shared conclusions |
| Build | 10, each owning its own folders | Code only against `interfaces.py`; stub what is missing |
| Model comparison | 2, acting as extraction models | Saw the app's real prompts, never the gold answers |
| Optimization | 4, each with one measured problem | Dev split and separate public samples only; log failures too |
| Verification | 2 (security, QA) that wrote none of the code | Test the real app, fix small defects, report the rest |

- The system architect role was done by the orchestrator, not a separate agent.
- Most agents were cut off once by a usage limit. Their files were on disk, so they resumed from there.
- Independent checks paid off: property tests found an entity-merging crash, security testing a PDF memory hole, QA a race
  between a commit and a question, and trying the app by hand an answer that quoted a planted injection.
- Mistakes worth avoiding: agents sharing `/tmp` overwrote each other's scratch files. Give each its own folder.

Rules: [agents/development_agents.md](agents/development_agents.md), [agents/communication_protocol.md](agents/communication_protocol.md).
Tasks and token totals: [agents/task_registry.json](agents/task_registry.json).
