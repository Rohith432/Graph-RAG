# Standards

Self-assessed, 2 January 2027. Nobody outside the project has reviewed this, and no audit or official test was run.

**Status:** *met* = what the row says we implement has a test or file behind it; *partly* = some of it, with the gap stated;
*not met* = the requirement applies and we do not do it; *not applicable*; *not checked*. A status covers the row as written,
not the whole standard.

**What was read.** Official pages were opened on 2 January 2027, some as copies stored by the fetch tool in the weeks before.
Each section ends its introduction with a **Checked** line saying what was read and what was not. Requirements are
paraphrased. Background: [research/notes/C-applicable_standards.md](research/notes/C-applicable_standards.md).

Test names below are in `backend/tests/` unless a path is given. Known security limits are in [SECURITY.md](SECURITY.md).

## OWASP Top 10 for LLM Applications 2026

**Checked** 2 January 2027 at
[genai.owasp.org](https://genai.owasp.org/top-10-for-llm-applications-2026/): the ten entry names and numbers. The page gives
no publication date (OWASP announced the list in a post whose address is dated 1 September 2026). The text of the entries was
not read, so each status is against our own reading of the entry's title.

| Item | What we implement | Proof | Status |
|---|---|---|---|
| LLM01 Prompt injection | Model has no tools; replies are schema-checked; quotes are verified. Injection is not solved, and real providers were never called | `test_security.py::test_I1_model_has_no_tools_and_only_schema_valid_json_is_used`, `test_security.py::test_I2_fabricated_quotes_and_foreign_citations_are_dropped_and_counted`, `test_security.py::test_I_injection_document_offline_is_only_quoted`, `test_chat.py::test_planted_instructions_change_nothing`, `test_security_chat.py::test_C4_a_document_cannot_store_a_fact_change_the_route_or_the_rights` | partly |
| LLM02 Sensitive information disclosure | Access groups filter before retrieval; conversations belong to one user; logs hold no content; the key is not stored. Whole-corpus signals remain (SECURITY.md, limits 1 and 5) | `test_security.py::test_A1_a_hidden_document_changes_nothing_another_group_sees`, `test_security.py::test_L1_logs_and_audit_carry_no_content`, `test_security.py::test_S1_key_is_never_stored_returned_or_logged`, `test_chat.py::test_every_conversation_route_is_limited_to_its_owner` | partly |
| LLM03 Excessive agency | The model gets no tools and starts no actions | `test_security.py::test_I1_model_has_no_tools_and_only_schema_valid_json_is_used` | met |
| LLM04 Supply chain | Locked dependencies with hashes; model hashes pinned; SBOM. No signature checks; no test looks for known vulnerabilities; the spaCy model cannot be audited | `test_standards.py::test_LLM04_every_downloaded_dependency_has_a_hash`, `test_standards.py::test_LLM04_a_changed_model_download_installs_nothing`, `test_standards.py::test_LLM04_local_model_files_match_the_pins`, `docs/sbom.cdx.json` | partly |
| LLM05 Data and model poisoning | Support counts distinct files; conflicts are shown. Edited copies count as separate sources | `test_security.py::test_P1g_support_counts_documents_and_conflicts_are_shown`, `test_security.py::test_P1g_known_limit_edited_copies_count_as_separate_sources` | partly |
| LLM06 Unbounded consumption | Limits on files, memory, time, request size and parameters. No request rate limit and no spending cap for a provider | `test_security.py::test_F5_over_limit_files_fail_cleanly_and_the_api_stays_responsive`, `test_security.py::test_Q_oversized_and_malformed_questions`, `test_standards.py::test_LLM06_request_parameters_are_bounded` | partly |
| LLM07 Misinformation | Every claim needs a quote; the app may decline. A quote shows that a document says it, not that it is true | `test_security.py::test_I2_fabricated_quotes_and_foreign_citations_are_dropped_and_counted`, `EVALUATION.md` | partly |
| LLM08 Hidden context exposure | Prompts hold no secrets or access rules | `test_prompts.py::test_no_secrets_access_rules_dates_or_open_variables` | met |
| LLM09 Vector and embedding weaknesses | Group filter applies to vector search. Ranking and entity resolution use corpus-wide statistics | `test_security.py::test_A1_a_hidden_document_changes_nothing_another_group_sees`, `test_security.py::test_A1_known_limit_keyword_order_uses_corpus_statistics` | partly |
| LLM10 Improper output handling | Output is shown as text only; strict content security policy. The browser test of the built page (`I4_U1`) was not run for this file and is not counted | `test_security.py::test_U1_content_security_policy`, `frontend/src/safety.test.ts` | partly |

## OWASP Top 10 for Agentic Applications 2026: ASI06 Memory & Context Poisoning

The app is not an agent (no tools, no autonomy). ASI06 applies because conversations and remembered facts are reused. The
other nine entries (ASI01 to ASI05, ASI07 to ASI10) were not assessed.

**Checked** 2 January 2027: publication date 9 December 2025
([resource page](https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/)); the ten entry names and
the ASI06 mitigations
([PDF](https://genai.owasp.org/wp-content/uploads/2026/11/OWASP-Top-10-for-Agentic-Applications-2026-12.6-1-1.pdf)). The rows
below are our grouping of those mitigations.

| Item | What we implement | Proof | Status |
|---|---|---|---|
| Own output is not trusted as evidence | Only the rewritten question reaches the answer writer. Earlier answers are still read to understand a follow-up | `test_chat.py::test_earlier_answers_never_reach_the_generator`, `test_security_chat.py::test_C5_a_rewrite_cannot_widen_what_is_searched` | partly |
| Instructions in a remembered fact | A fact with an instruction does not change the rewrite | `test_conversation.py::test_fact_with_an_instruction_changes_nothing`, `test_security_chat.py::test_C4_a_fact_cannot_change_rights_answers_or_other_users` | met |
| Separation between users | Conversations and facts are filtered by user name; answers shaped by a fact are not cached | `test_chat.py::test_every_conversation_route_is_limited_to_its_owner`, `test_chat.py::test_answers_shaped_by_a_fact_are_not_cached` | met |
| Memory follows document access | Stored answers are withheld after revocation and erased after deletion | `test_chat.py::test_a_revoked_group_disappears_from_history`, `test_chat.py::test_a_deleted_document_disappears_from_history` | met |
| View and delete memory | Facts and conversations can be listed and deleted; removing a user removes them | `test_chat.py::test_facts_through_the_api`, `test_standards.py::test_privacy_removing_a_user_removes_their_memory` | met |
| Expiry | Conversations expire after 30 days by default. Remembered facts never expire | `PRIVACY.md` | partly |
| Screening, provenance and encryption of memory | Facts are the user's own words. No content scan before saving, no trust score or unusual-update detection, no encryption at rest | `backend/graphrag/conversation/store.py` | not met |

## OWASP ASVS 5.0.0, Level 1

All 70 Level 1 requirements, by number (cited as `v5.0.0-<number>`), each with a short description of ours, not ASVS text.
Level 1 only; Levels 2 and 3 were not assessed. Chapter V16 has no Level 1 requirements.

**Checked** 2 January 2027: numbers, levels, chapter names and texts from the
[v5.0.0 release in the official repository](https://github.com/OWASP/ASVS/tree/v5.0.0/5.0). "Code read" rows have no
dedicated test.

### V1 Encoding and sanitization, V2 Validation and business logic

| Requirement | What we implement | Proof | Status |
|---|---|---|---|
| 1.2.1 to 1.2.3 Output and URL encoding, JSON | Text rendering, JSON serialisation, encoded path and query values, no links built from document text | `frontend/src/safety.test.ts`, `frontend/src/api.ts` | met |
| 1.2.4 Database queries | Values are bound; hostile search and SQL strings are data | `test_security.py::test_Q_injection_strings_are_data` | met |
| 1.2.5 OS commands, 1.3.2 No dynamic code | Argument lists, no shell, no `eval` or `exec` | `test_standards.py::test_ASVS_no_shell_and_no_dynamic_code`, `backend/graphrag/ingestion/sandbox.py` | met |
| 1.3.1 Sanitising HTML from editors | The app takes no HTML from an editor | | not applicable |
| 1.5.1 Safe XML parsing | DTD and entities refused | `test_security.py::test_F3_external_entities_never_resolve` | met |
| 2.1.1 Documented validation rules | Field bounds in the API description. File checks are not written down as rules in one place | `docs/openapi.json`, `docs/API_CONTRACT.md` | partly |
| 2.2.1, 2.2.2 Validation on the server | Typed request bodies with bounds | `test_security.py::test_Q_oversized_and_malformed_questions`, `test_standards.py::test_LLM06_request_parameters_are_bounded` | met |
| 2.3.1 Steps of a flow in order | No multi-step business flows | | not applicable |

### V3 Web frontend, V4 API, V5 Files

| Requirement | What we implement | Proof | Status |
|---|---|---|---|
| 3.2.1, 3.2.2 No rendering in the wrong context | Content security policy, `nosniff`, text-only rendering | `test_security.py::test_U1_content_security_policy`, `frontend/src/safety.test.ts` | met |
| 3.3.1 Cookie attributes | No cookies are set | `test_standards.py::test_ASVS_no_cookies_and_no_cached_api_replies` | not applicable |
| 3.4.1 Strict-Transport-Security | Not sent: plain HTTP on loopback | `backend/graphrag/security/middleware.py` | not met |
| 3.4.2, 3.5.1 to 3.5.3 Cross-origin requests | No CORS headers; a custom token header forces a preflight that is never granted; changes use POST, PATCH and DELETE | `test_standards.py::test_ASVS_no_cross_origin_grant`, `test_security.py::test_W2_foreign_origins_change_nothing` | met |
| 4.1.1 Content-Type with charset | Text files say UTF-8; the SVG icon does not | `test_standards.py::test_ASVS_content_types_known_limit` | partly |
| 4.4.1 WebSocket over TLS | No WebSockets | `backend/graphrag/security/middleware.py` | not applicable |
| 5.2.1, 5.2.2 Size and content of files | Size limits; extension and content must agree; archive limits | `test_security.py::test_F1_type_and_size_are_checked_and_nothing_partial_stays`, `test_security.py::test_F2_zip_attacks_are_rejected_in_bounded_memory` | met |
| 5.3.1, 5.3.2 No execution, no user paths | Uploads are outside the web folder under generated names | `test_security.py::test_F4_names_never_become_paths` | met |

### V6 Authentication, V7 Sessions

The access token is both the credential and the session. There are no passwords.

| Requirement | What we implement | Proof | Status |
|---|---|---|---|
| 6.1.1, 6.3.1 Defence against guessing | No rate limit and no document describing one. Tokens are 256 random bits | `backend/graphrag/security/principals.py` | not met |
| 6.2.1 to 6.2.8, 6.4.2 Password rules and hints | No user passwords or hints | `backend/graphrag/security/principals.py` | not applicable |
| 6.3.2 No default accounts | `local-admin` always exists, with a random token, and cannot be removed | `backend/graphrag/security/principals.py` | partly |
| 6.4.1 Initial secrets expire | The generated token stays valid until it is replaced with `user rotate` | `test_standards.py::test_ASVS_tokens_do_not_expire_known_limit` | not met |
| 7.2.1, 7.2.3 Server-side check, strong random tokens | Checked by the server; 32 random bytes | `test_security.py::test_W3_every_declared_route_needs_a_token`, `test_standards.py::test_ASVS_tokens_are_long_random_and_die_with_their_user` | met |
| 7.2.2, 7.2.4 Dynamic session tokens, new one per sign-in | One token per user, replaced only by command | `test_standards.py::test_ASVS_a_token_can_be_replaced_and_the_old_one_dies` | partly |
| 7.4.1 Ending a session | Closing the tab or a refused request clears the browser's copy; the token stays valid on the server until replaced | `frontend/src/session.ts`, `test_standards.py::test_ASVS_tokens_do_not_expire_known_limit` | not met |
| 7.4.2 Removed users lose access | Removing a user ends their token at once | `test_standards.py::test_ASVS_tokens_are_long_random_and_die_with_their_user` | met |

### V8 to V15

| Requirement | What we implement | Proof | Status |
|---|---|---|---|
| 8.1.1 Documented authorization rules | Groups, administrator routes and owner-only conversations are described, not as one rule set. Any member of a group may delete its documents | `docs/API_CONTRACT.md`, `SECURITY.md` | partly |
| 8.2.1, 8.2.2, 8.3.1 Function and data access, enforced on the server | Access groups, administrator routes, owner-only conversations | `test_security.py::test_A1_revocation_takes_effect_on_the_next_request`, `test_standards.py::test_ASVS_administrator_routes_refuse_other_users`, `test_security_chat.py::test_C1_ids_of_another_user_are_worth_nothing_on_any_route` | met |
| 9.1.1 to 9.2.1 (four) Self-contained tokens, 10.4.1 to 10.4.5 OAuth server | Not used | `backend/graphrag/security/principals.py` | not applicable |
| 11.3.1, 11.3.2 Approved ciphers | The app encrypts nothing itself (no encryption at rest) | `SECURITY.md` | not applicable |
| 11.4.1 Approved hashes | SHA-256 | `backend/graphrag/security/principals.py` | met |
| 12.1.1 TLS versions | Provider calls use library defaults, which were not examined | `backend/graphrag/llm/providers.py` | not checked |
| 12.2.1, 12.2.2 TLS for external services | No external-facing service: loopback only | `test_security.py::test_W1_real_server_listens_on_loopback_only_and_checks_host` | not applicable |
| 13.4.1 No source control data | `.git` is not served, but a run from a clone leaves it readable to the program | `test_standards.py::test_ASVS_no_debug_pages_and_no_files_outside_the_web_page` | partly |
| 14.2.1 No sensitive data in URLs | Tokens and keys are never in a query string. Document and entity search words are (access log off) | `frontend/src/api.ts`, `backend/graphrag/cli.py` | partly |
| 14.3.1 Client data cleared at session end | A refused token clears session storage and the page state; closing the tab does too (code read) | `frontend/src/session.ts`, `frontend/src/App.tsx` | met |
| 15.1.1, 15.2.1 Time limits for fixing components | No remediation times are defined; one known Pillow finding is open (SECURITY.md) | `SECURITY.md` | not met |
| 15.3.1 Only needed fields are returned | Replies leave out stored file names and token hashes | `test_standards.py::test_ASVS_replies_leave_out_internal_fields` | met |

## NIST AI RMF 1.0 and AI 600-1: risk register

A short register arranged by the framework's Map, Measure and Manage functions. Govern: one developer owns the project;
review this file at each release. Risk names in brackets are from NIST AI 600-1, the generative AI profile (July 2024). Its
other six risks (CBRN; dangerous or hateful content; environmental impacts; harmful bias; intellectual property; obscene or
abusive content) were not assessed.

**Checked** 2 January 2027: AI RMF 1.0 is current and a draft "SI RMF 2.0" (9 December 2026, comments until 8 February 2027)
is not final ([nist.gov](https://www.nist.gov/itl/ai-risk-management-framework)); AI 600-1 date and risk names
([PDF](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf)). The function names and the framework's own text were not
read.

| Risk (Map) | Measure | Manage | Proof | Status |
|---|---|---|---|---|
| Wrong statements (Confabulation) | Evaluation runs on reserved questions | Quote check, abstention, inferred claims marked | `EVALUATION.md`, `test_security.py::test_I2_fabricated_quotes_and_foreign_citations_are_dropped_and_counted` | partly |
| Injection through documents (Information Security) | Hostile-document tests with a fake provider | No tools, schema check | `test_chat.py::test_planted_instructions_change_nothing` | partly |
| Personal data (Data Privacy) | Deletion and access tests | Offline by default, retention, export, delete | `PRIVACY.md`, `test_security.py::test_S2_offline_mode_makes_no_network_calls` | partly |
| Poisoned or conflicting sources (Information Integrity) | Tests with repeated and conflicting claims | Show both sides | `test_security.py::test_P1g_support_counts_documents_and_conflicts_are_shown` | partly |
| Models, providers, packages (Value Chain and Component Integration) | SBOM | Pinned hashes | `docs/sbom.cdx.json`, `test_standards.py::test_sbom_lists_every_locked_package_and_every_model` | partly |
| Over-reliance by the reader (Human-AI Configuration) | Not measured | Sources beside answers; label on model-written answers | `frontend/src/views/Turn.tsx`, `frontend/src/conversation.test.ts` | partly |

## WCAG 2.2 AA (web page)

No screen reader, keyboard walkthrough or automated accessibility scanner was run for this file, and conformance needs every
level A and AA criterion on full pages, so **no conformance is claimed**. Criteria not listed were not checked.

**Checked** 2 January 2027 at [w3.org](https://www.w3.org/TR/WCAG22/), Recommendation of 12 December 2024: numbers, names and
the thresholds used here. Levels: 2.1.1, 2.4.1 and 3.1.1 are A; the others are AA.

| Criterion | What we implement | Proof | Status |
|---|---|---|---|
| 1.4.3 Contrast (Minimum) | Main text colour pairs reach 4.5:1 in both themes (large text would need 3:1); the rendered page was not measured | `test_standards.py::test_web_text_colours_reach_4_5_to_1_in_both_themes` | partly |
| 3.1.1 Language of Page | `lang="en"` | `test_standards.py::test_web_page_declares_its_language` | met |
| 4.1.3 Status Messages | Only the newest reply is put in a live region; other messages were not reviewed | `frontend/src/views/Ask.tsx`, `frontend/src/conversation.test.ts` | partly |
| 2.4.1 Bypass Blocks | Skip link to the content; not tried with a keyboard or screen reader | `test_standards.py::test_web_page_has_a_skip_link_with_a_target` | partly |
| 2.1.1 Keyboard | Native controls; the graph has a list view instead of the canvas | `frontend/src/GraphCanvas.tsx` | not checked |
| 2.4.7 Focus Visible | Focus outline | `frontend/src/styles.css` | not checked |
| 2.4.11 Focus Not Obscured (Minimum), 2.5.8 Target Size (Minimum, 24 by 24 CSS pixels), 1.4.10 Reflow (320 CSS pixels wide) | | | not checked |

## Interfaces and releases

**Checked** 2 January 2027: [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457.html) (July 2023, replaces RFC 7807);
[OpenAPI versions](https://spec.openapis.org/oas/) (latest 3.2.1; latest 3.1 patch 3.1.2; the specification text was not
read); [SemVer 2.0.0](https://semver.org/spec/v2.0.0.html); [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/);
[CycloneDX 1.7](https://cyclonedx.org/news/cyclonedx-v1.7-released/) (21 October 2025) is newer than the 1.6 we write.

| Standard | What we implement | Proof | Status |
|---|---|---|---|
| RFC 9457 Problem Details | `application/problem+json` with `type` (`about:blank`, title = status phrase), `title`, `status`, `detail`, and `errors` without input values. All members are optional in the RFC; `instance` is not sent | `backend/graphrag/api/problems.py`, `test_standards.py::test_rfc9457_errors_from_routes_and_routing`, `test_standards.py::test_rfc9457_validation_errors_name_fields_and_repeat_no_input`, `test_standards.py::test_rfc9457_errors_from_the_request_guard` | met |
| OpenAPI 3.1 (document says 3.1.0) | Generated from the app and kept current. Structure is checked by our own test, not against the published schema; many replies have no body schema | `docs/openapi.json`, `test_standards.py::test_openapi_file_is_current`, `test_standards.py::test_openapi_has_3_1_structure` | partly |
| Semantic Versioning 2.0.0 | One X.Y.Z version (0.y.z, initial development) in Python and web. The specification requires a declared public API; none is declared. No release tags were checked | `test_standards.py::test_semver_versions_agree` | partly |
| Keep a Changelog 1.1.0 | Unreleased section, dated versions, the standard change types, SemVer stated. Versions are not links | `CHANGELOG.md`, `test_standards.py::test_changelog_uses_the_standard_headings` | partly |
| CycloneDX 1.6 | SBOM of both lock files and both models, checked against the 1.6 schema. System programs are not listed | `docs/sbom.cdx.json`, `test_standards.py::test_sbom_matches_the_cyclonedx_1_6_schema`, `test_standards.py::test_sbom_file_is_current` | met |

Refresh after changing routes, models or lock files:
`.venv/bin/python scripts/export_openapi.py` and `.venv/bin/python scripts/make_sbom.py`.

## Only if the app is offered to others

General information, not legal advice. Sharing an installation or publishing the code can change which duties apply.

**Checked** 2 January 2027:
- EU AI Act, Regulation (EU) 2024/1689,
  [Official Journal text](https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32024R1689): Article 2(8), (10), (12)
  and Article 50. Research and testing before release are outside it, as is purely personal, non-professional use by a
  deployer (not a provider). The free and open-source exemption does **not** cover systems under Article 50. Later amendments
  (the 2026 "AI Omnibus") and the application dates were not read; law-firm summaries give 2 August 2026 for Article 50.
- GDPR, Regulation (EU) 2016/679, [Article 2(2)(c) and recital 18](https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32016R0679):
  purely personal or household activity is outside it. No other article was read.
- India DPDP Act 2023,
  [sections 1(2), 3(c), 8 and 11 to 13](https://www.meity.gov.in/static/uploads/2024/06/2bf1f0e9f04e6fb4f8fef35e82c42aa5.pdf):
  processing by an individual for personal or domestic purposes is outside it.
- DPDP Rules 2025: notified 14 November 2025 with an 18-month phased start
  ([government release](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf)), so
  about May 2027. The Rules themselves were not read; a vendor blog gives 13 May 2027 for most duties.

| Law | What exists | Proof | Status |
|---|---|---|---|
| EU AI Act, Article 50(1) and (5): tell people it is AI, clearly, by first contact | Model-written answers are labelled "AI-generated" with the answer. Nothing says so before the first question | `frontend/src/views/Turn.tsx`, `frontend/src/conversation.test.ts` | partly |
| EU AI Act, Article 50(2): machine-readable marking of generated text | API replies name the generator; that is not a marking scheme | `backend/graphrag/models.py` | not met |
| India DPDP Act 2023, sections 8 and 11 to 13 | Export, deletion and retention. No consent, correction process, breach notice, published contact or grievance process; no encryption at rest | `PRIVACY.md`, `test_chat.py::test_every_conversation_route_is_limited_to_its_owner` | partly |
| GDPR duties | The same controls. No lawful basis, processor terms or breach process | `PRIVACY.md` | not checked |
