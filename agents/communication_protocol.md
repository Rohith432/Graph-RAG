# Agent communication protocol

Context tiers: (1) task, interfaces, acceptance criteria, constraints - always sent; (2) relevant
architecture and research - linked by path; (3) history and past experiments - read only if needed.

Agents write results to files and return a short report with: Task ID, Status, Modified files,
Decisions, Tests, Results, Blockers, Next action. Never paste file contents back. Agents edit only
the paths assigned to them. Agents do not run git commands that write (the orchestrator commits).

## Research deliverable
`research/notes/<id>.md` (max ~1200 words): findings, trade-offs, **recommendation for this project**,
contradictions/uncertainties. Mark each claim's evidence level: [primary-read], [secondary], [abstract-only],
[unverified]. `research/notes/<id>.sources.json`: list of
`{"title","url","authors_or_org","date","type","read_level","summary"}` - only sources actually opened.
Write in your own words; no quotes of 15 or more words.
