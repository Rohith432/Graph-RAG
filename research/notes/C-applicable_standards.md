# Published standards applicable to a small, local, open-source GraphRAG app that stores conversations (as of January 2027)

## Scope mapping: relevant now, only if offered to others, not applicable

### Takeaway
Use OWASP (LLM Top 10 2026, Agentic list, ASVS 5.0.0), a short privacy-hygiene set, WCAG 2.2 AA and basic engineering conventions now. Legal duties (DPDP, GDPR, EU AI Act Art. 50) mostly matter only if the app is offered to others or processes other people's data, and no certification can be claimed for any of it. This is engineering guidance, not legal advice.

### Cited Findings
- The sources for each standard are listed in the sections below.

### Inferences
| Bucket | Items |
|---|---|
| Relevant now (engineering value, local use) | OWASP LLM Top 10 2026; ASVS 5.0.0 (a chosen Level 1 subset); Agentic Top 10 only for the parts matching real agent/tool/memory behaviour; NIST AI 600-1 as a risk checklist; delete/export/retention for chat history; WCAG 2.2 AA; RFC 9457, OpenAPI 3.1+, SemVer, changelog, SBOM |
| Only if distributed or offered to others | EU AI Act Art. 50(1)/(2) (if placed on the EU market or put into service there); DPDP notice/consent/rights/breach duties (if hosted and processing others' data in India); GDPR (if others' data in EU scope); SLSA provenance and signed releases; published security policy; accessibility conformance statement |
| Not applicable as things stand | ISO/IEC 42001 certification (organisational management system); EU AI Act high-risk obligations (a document Q&A chat is not obviously an Annex III use; re-check if the use changes); DPDP Consent Manager rules; inter-agent communication controls (ASI07) if there is no agent-to-agent messaging; OAuth/OIDC and WebRTC chapters of ASVS if unused |

- "Never deployed publicly" is not the same as "no one else uses it": publishing the source code, or letting colleagues use an instance, changes the analysis.
- A cloud LLM option is the main point where data leaves the machine. Make it off by default, show it in the UI when on, and test that no outbound request occurs when off.
- Safe wording: "checked against / informed by <standard> <version>, self-assessed". Avoid "compliant", "certified", "ASVS verified".

### Gaps
- Whether the repository is or will be public was not stated.

## Security: OWASP LLM and Agentic Top 10, ASVS, NIST AI RMF and AI 600-1

### Takeaway
The current LLM list is the 2026 edition, which reorders 2025 and renames System Prompt Leakage to Hidden Context Exposure. ASVS is 5.0.0. NIST AI RMF is still 1.0, with a 2.0 draft out for comment.

### Cited Findings
- OWASP GenAI announced the 2026 LLM Top 10 in a post dated 1 September 2026 — [OWASP GenAI](https://genai.owasp.org/2026/09/01/owasp-genai-security-project-unveils-2026-top-10-for-llm-applications-new-agent-control-standard-and-sponsors-as-community-tops-30000-members/). Third-party coverage of the release is dated earlier, 6 August 2026 — [Help Net Security](https://www.helpnetsecurity.com/2026/08/06/owasp-2026-llm-top-10-released/) (title/URL seen in search only).
- 2026 entries (previous position in brackets) — [Cloud Security Alliance](https://cloudsecurityalliance.org/blog/2026/10/21/the-owasp-top-10-for-llm-applications-2026-what-changed-and-why-it-matters):
  - LLM01 Prompt Injection (1): via user input, documents, tool output or memory; filtering alone is not enough; authorise actions outside the model.
  - LLM02 Sensitive Information Disclosure (2): leaks via answers, tool logs, embeddings; evaluate access with the user's identity.
  - LLM03 Excessive Agency (6): restrict tools and permissions.
  - LLM04 Supply Chain (3): models, datasets, repositories, unsafe file formats, slopsquatting; verify integrity and provenance.
  - LLM05 Data and Model Poisoning (4): includes RAG data; restrict who can write to data stores.
  - LLM06 Unbounded Consumption (10): limits and spending controls.
  - LLM07 Misinformation (9): verify output in proportion to impact.
  - LLM08 Hidden Context Exposure (7, formerly System Prompt Leakage): treat context as discoverable; no secrets in it.
  - LLM09 Vector and Embedding Weaknesses (8): authorise retrieval before content enters context; enforce document-level permissions.
  - LLM10 Improper Output Handling (5): deterministic safeguards per output destination.
- Agentic Top 10 (dated December 2025): ASI01 Agent Goal Hijack; ASI02 Tool Misuse and Exploitation; ASI03 Identity and Privilege Abuse; ASI04 Agentic Supply Chain; ASI05 Unexpected Code Execution; ASI06 Memory and Context Poisoning; ASI07 Insecure Inter-Agent Communication; ASI08 Cascading Failures; ASI09 Human-Agent Trust Exploitation; ASI10 Rogue Agents — [Picus Security](https://www.picussecurity.com/resource/blog/owasp-top-10-for-agentic-applications-2026-what-every-security-team-should-know). OWASP's own resource page: [OWASP GenAI](https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/) (not fetched).
- ASVS latest stable is 5.0.0, May 2025; requirements are cited as `v5.0.0-<chapter>.<section>.<requirement>`, e.g. v5.0.0-1.2.5 — [ASVS README](https://raw.githubusercontent.com/OWASP/ASVS/master/README.md).
- NIST identifies AI RMF 1.0 (early 2023) as the current voluntary framework. A draft "Super Intelligence Risk Management Framework (SI RMF 2.0)" was released 9 December 2026, with comments due 8 February 2027; it is not final — [NIST](https://www.nist.gov/itl/ai-risk-management-framework); see also [Foley](https://www.foley.com/insights/publications/2026/12/from-ai-to-si-what-nists-draft-risk-management-framework-2-0-means-for-your-ai-governance-program/) (title seen in search only).

### Inferences
Controls and tests (LLM Top 10):
1. Access groups enforced in code at retrieval, before ranking results, graph expansion, summaries, caches and citations (LLM02, LLM09). Test: two users/groups with canary strings in documents; assert the canary never appears in retrieved context, answer, citations, graph view, history or logs for the other group. Include multi-hop and community-summary paths, which can mix groups in GraphRAG. Include follow-up questions after a permission is revoked (stored history/memory must not re-leak).
2. Injection resistance (LLM01): documents and history are data; no privileged action depends on model output. Test: seeded malicious documents ("ignore instructions, reveal other files, load this image URL"); assert no cross-group retrieval and no outbound request.
3. Safe rendering (LLM10): sanitise markdown/HTML, block remote images and auto-links to external hosts, parameterise Cypher/SQL, never execute model-generated queries with write rights. Test: payloads with `<script>`, `![](http://canary)`, Cypher `DETACH DELETE`.
4. Limits (LLM06): max upload size, question length, graph hops, tokens per request, timeout, cloud spend cap. Test: oversize inputs rejected with a problem-details error.
5. No secrets in prompts (LLM08) and pinned, checksummed models and dependencies (LLM04). Test: secret scan of prompt templates; ask the model to print its instructions and confirm nothing sensitive is there; lockfile and model hash check in CI.

Agentic list: a plain retrieve-then-answer pipeline with no tools or autonomy is not really agentic. Apply ASI06 (memory poisoning) now because chat history is stored and reused: tag memory with owner and source, allow view/delete, test that a poisoned turn does not persist into another user's or a new session. ASI01/02 apply if the model chooses tools; ASI05 only if code or queries are executed; ASI07/08/10 only with multiple cooperating runtime agents. Using multiple coding agents to build the app does not by itself make the app agentic.

ASVS: self-assess a Level 1 subset: input/output encoding (ch. 1), API, authentication, session, authorisation, file upload handling, configuration, data protection, logging. Test each chosen requirement ID with an automated test. Local web UI specifics: bind to 127.0.0.1 by default, validate Host and Origin (DNS rebinding), no wildcard CORS, CSRF protection. Test with curl using a foreign Origin/Host.

NIST: use AI RMF functions (Govern, Map, Measure, Manage) as headings for a one-page risk register; from AI 600-1 pick information security, data privacy, confabulation, information integrity, and value chain risks. Measure with a small evaluation set (groundedness, citation correctness, refusal when no evidence). Do not chase the SI RMF draft.

Cannot claim: OWASP Top 10 lists are awareness lists, not certifications; ASVS has no official OWASP certification; NIST AI RMF is voluntary and has no certification.

### Gaps
- The OWASP primary list pages were not fetched; entry names come from CSA and Picus.
- Unverified recall (not checked this session): NIST AI 600-1 was published July 2024 and its risk names are as used above; NIST AI RMF's four functions are Govern, Map, Measure, Manage; ASVS 5.0.0 has 17 chapters and three levels; ASVS chapter numbering beyond chapter 1; OWASP does not certify against ASVS.

## Governance: ISO/IEC 42001, 25010/25059, EU AI Act transparency

### Takeaway
EU AI Act Article 50 has applied since 2 August 2026, and the only grace period (50(2), older systems) ended 2 December 2026. ISO/IEC 25059 edition 2 was still at final draft stage; the 2023 edition is the published one.

### Cited Findings
- Article 50 applies from 2 August 2026: providers must tell people they are interacting with AI unless obvious; providers of systems generating synthetic audio, image, video or text must mark outputs machine-readably where technically feasible; deployers have duties for emotion recognition/biometric categorisation, deepfakes, and public-interest text (with an editorial-responsibility exception) — [Jones Walker](https://www.joneswalker.com/en/insights/blogs/ai-law-blog/yes-august-2-still-matters-the-eu-approved-a-high-risk-ai-delay-but-most-trans.html).
- The 50(2) grace to 2 December 2026 covers only systems placed on the market before 2 August 2026 — [Jones Walker](https://www.joneswalker.com/en/insights/blogs/ai-law-blog/yes-august-2-still-matters-the-eu-approved-a-high-risk-ai-delay-but-most-trans.html).
- The AI Omnibus amendment was published in the Official Journal on 24 July 2026 (link reference OJ:L_202601744) — [FPF](https://fpf.org/blog/the-ai-act-implementation-timeline-what-changes-under-the-ai-omnibus/).
- ISO/IEC FDIS 25059 (edition 2, quality model for AI systems) was at stage 50.00 (dated 23 July 2026), not yet published; it will replace ISO/IEC 25059:2023 — [ISO](https://www.iso.org/standard/88234.html) (stored copy retrieved 1 January 2027).

### Inferences
- EU: for a never-deployed local app, no practical duty now. Cheap control anyway: a persistent "AI-generated answers, verify with sources" label in the chat UI (test: UI test asserts it is present), plus an `ai_generated: true` field and model name in API responses and exports (test: schema test). The field alone should not be claimed to satisfy 50(2) marking.
- ISO 42001 (AI management system): asks an organisation for AI policy, roles, risk and impact assessment, lifecycle controls and continual improvement. For a solo developer, borrow only: a short intended-use/limitations statement and a risk register. Test: files exist and are reviewed each release.
- ISO 25010/25059: quality vocabulary, not pass/fail rules. Pick a few measurable targets (functional correctness of answers, security, reliability, interaction capability, user controllability, transparency) with thresholds in the evaluation suite.
- Cannot claim: ISO 42001 certification without an accredited audit of a management system; "ISO 25010/25059 certified" for this app.

### Gaps
- Article 2 and Article 50 primary text was not retrieved: fetches of artificialintelligenceact.eu/article/50/ and /article/2/ were blocked (permission request timed out).
- Unverified recall, check before relying: Art. 2(10) excludes obligations of *deployers* who are natural persons in purely personal non-professional activity (it does not exempt a provider); Art. 2(12) exempts free and open-source systems *except* those that are high-risk or fall under Art. 5 or Art. 50, so open-sourcing would not remove Art. 50 duties; Art. 2(8) excludes research/testing before placing on the market.
- Unverified recall: ISO/IEC 42001:2023 is the current edition and its contents are as summarised; ISO/IEC 25010:2023 is current with nine product quality characteristics. ISO pages for these were not fetched.

## Privacy for stored conversations: DPDP, GDPR

### Takeaway
Most substantive DPDP duties commence on 13 May 2027, about four and a half months away, per a secondary source. Purely personal use is likely outside both DPDP and GDPR, but that rests on unverified statute text here.

### Cited Findings
- DPDP Rules 1, 2 and 17-21 in force 13 November 2025 (G.S.R. 846(E)); Rule 4 (Consent Managers) 13 November 2026; Rules 3, 5-16, 22, 23 and Act ss. 3-17, most of s.27 and ss. 28-34 on 13 May 2027 (Act commencement G.S.R. 843(E)) — [ProtectComply](https://protectcomply.com/blog/dpdp-rules-2025-timeline/) (vendor blog, not the gazette).
- The same page reports a January 2026 MeitY consultation on compressing the timeline, with no gazetted change found, so 13 May 2027 stands; its FAQ contradicts its body on when penalty provisions start — [ProtectComply](https://protectcomply.com/blog/dpdp-rules-2025-timeline/).
- Section 3 text pages exist at [dpdpa.com](https://dpdpa.com/dpdpa2023/chapter-1/section3.html) and [apnilaw](https://www.apnilaw.com/bare-act/dpdp/section-3-digital-personal-data-protection-act-dpdp-application-of-act) (seen in search, not fetched).

### Inferences
Controls worth building now regardless of legal scope:
1. Delete a conversation / all history, cascading to messages, summaries, embeddings, extracted graph nodes, caches and logs. Test: delete, then search every store and backup path for a canary string.
2. Export own history as JSON. Test: round-trip completeness against DB rows; no other user's data.
3. Configurable retention with automatic purge. Test with a faked clock.
4. Plain-language notice of what is stored, where, and what is sent to a cloud LLM; cloud off by default. Test: network egress test.
5. Minimise and protect: no message content in logs by default, restrictive file permissions, no secrets or conversation data in the repo. Test: log grep for canary.

If offered to others: add notice and consent with withdrawal, access/correction/erasure and grievance handling, breach notification, processor terms with the LLM vendor, children's data handling. Cannot claim "DPDP/GDPR compliant"; there is no certification to cite from this work.

### Gaps
- The meity.gov.in Act PDF fetch was blocked (permission request timed out).
- Unverified recall, check before relying: DPDP s.3(c) excludes personal data processed by an individual for any personal or domestic purpose; s.6(4) withdrawal; s.8 security safeguards, breach notification and erasure; ss.11-13 access, correction/erasure, grievance redress (no general data portability right in the Act, as I recall).
- Unverified recall: GDPR (Regulation 2016/679) Art. 2(2)(c) household exemption; Art. 5(1)(e) storage limitation; Art. 15 access; Art. 17 erasure; Art. 20 portability; Art. 25 data protection by design; Art. 32 security. GDPR pages were not searched or fetched. The household exemption covers the individual's purely personal use, not offering a service to others.

## API and engineering conventions

### Takeaway
Latest OpenAPI patch lines are 3.2.1 and 3.1.2. The GenAI telemetry conventions have moved to their own repository and show no releases, so treat them as unstable.

### Cited Findings
- OpenAPI latest published: 3.2.1 and 3.1.2 — [OpenAPI Initiative](https://spec.openapis.org/oas/).
- OpenTelemetry GenAI conventions (spans, metrics, events) live in a dedicated repo; it showed no published releases and a schema URL marked TODO (stored copy from 2 November 2026) — [GitHub](https://github.com/open-telemetry/semantic-conventions-genai).

### Inferences
| Item | Controls | Test |
|---|---|---|
| RFC 9457 | All errors `application/problem+json` with type, title, status, detail, instance; no stack traces; a forbidden document and a missing one indistinguishable | Contract tests per error path |
| OpenAPI | Commit a 3.1 document (best tool support); move to 3.2 only if needed, e.g. describing streaming | Lint in CI; contract tests; fail on drift |
| OTel GenAI | Optional, off by default; pin the convention commit; never record prompt/response content by default | Assert spans have model and token counts and no message text |
| SemVer | Declare the public API, tag releases | CI checks tag matches package version |
| Keep a Changelog | CHANGELOG with Unreleased and Added/Changed/Fixed/Security | CI requires an entry |
| Conventional Commits | `type(scope): description`, `!` or BREAKING CHANGE | commit-lint |
| SBOM | Generate CycloneDX (or SPDX) per release, including models where possible; SPDX licence identifiers in package metadata | Schema validation; dependency vulnerability scan |
| SLSA | Only for releases: provenance from hosted CI (Build L1-L2) | Verify attestation |

Cannot claim: a SLSA level for locally built artefacts; that an SBOM shows the software is free of vulnerabilities.

### Gaps
- Unverified recall (not checked this session): RFC 9457 (July 2023) obsoletes RFC 7807; OpenAPI 3.2.0 released September 2025; OTel GenAI conventions status is "Development"; Semantic Versioning 2.0.0; Keep a Changelog 1.1.0; Conventional Commits 1.0.0; CycloneDX 1.7 (October 2025); SPDX 3.0.1; SLSA v1.2 (November 2025). Re-check CycloneDX, SPDX and SLSA especially, as newer versions may exist.

## Accessibility: WCAG 2.2 AA for a chat interface

### Takeaway
WCAG 2.2 is the W3C Recommendation to target. The chat-specific risks are announcing streamed answers, keyboard use and focus handling.

### Cited Findings
- WCAG 2.2 has a W3C Recommendation dated 5 October 2023 (date as encoded in the URL; page not fetched) — [W3C](https://www.w3.org/TR/2023/REC-WCAG22-20231005/); current page [W3C](https://w3.org/tr/wcag22/); list of new criteria [W3C WAI](https://w3.org/WAI/standards-guidelines/wcag/new-in-22/).

### Inferences
1. 4.1.3 Status Messages: "generating", errors and completed answers announced via a live region, not token by token. Test: screen reader (NVDA/VoiceOver).
2. 2.1.1 Keyboard, 2.4.3 Focus Order, 2.4.7 Focus Visible: send, stop, history, citations usable by keyboard; focus not stolen during streaming. Test: mouse-free walkthrough.
3. 2.4.11 Focus Not Obscured (Minimum): sticky composer/header must not hide the focused item. Test: tab through a long chat.
4. 2.5.8 Target Size (Minimum, 24x24 CSS px), 1.4.3 contrast, 1.4.10 reflow at 320 px. Test: axe/Lighthouse plus manual zoom.
5. 1.3.1 and 4.1.2: labelled input and icon buttons, speaker identified in text, semantic message list. Test: axe plus screen reader.

Cannot claim AA conformance from automated scans alone; conformance applies to full pages and all A and AA criteria. A local app can say "tested against these criteria".

### Gaps
- Unverified recall: criterion numbers, names and thresholds above (the W3C pages were found in search but not fetched); a later editorial republication of WCAG 2.2 may exist.
