# Standards

Self-assessed, 2027-01-02. Nobody outside the project has reviewed this, and no audit or official test was run.

**Status:** *met* = what the row says we implement has a test or file behind it; *partly* = some of it, with the gap stated;
*not applicable*; *not checked*. A status covers the row as written, not the whole standard.

**Not checked against the primary text.** No standard was opened while writing this file. Names, numbers and requirements
are **from general knowledge, not checked**, or come from the secondary sources listed as such in
[research/notes/C-applicable_standards.md](research/notes/C-applicable_standards.md): the OWASP list entries (from the Cloud
Security Alliance and Picus Security, not OWASP's own pages), the EU AI Act dates (law-firm summaries) and the DPDP dates (a
vendor blog). Verify them before relying on them.

Test names below are in `backend/tests/` unless a path is given. Known security limits are in [SECURITY.md](SECURITY.md),
which was written before conversations were added.

## OWASP Top 10 for LLM Applications 2026

| Item | What we implement | Proof | Status |
|---|---|---|---|
| LLM01 Prompt injection | Model has no tools; replies are schema-checked; quotes are verified. Injection is not solved, and real providers were never called | `test_security.py::test_I1_model_has_no_tools_and_only_schema_valid_json_is_used`, `test_security.py::test_I2_fabricated_quotes_and_foreign_citations_are_dropped_and_counted`, `test_security.py::test_I_injection_document_offline_is_only_quoted`, `test_chat.py::test_planted_instructions_change_nothing` | partly |
| LLM02 Sensitive information disclosure | Access groups filter before retrieval; conversations belong to one user; logs hold no content; the key is not stored. Whole-corpus signals remain (SECURITY.md, limits 1 and 5) | `test_security.py::test_A1_a_hidden_document_changes_nothing_another_group_sees`, `test_security.py::test_L1_logs_and_audit_carry_no_content`, `test_security.py::test_S1_key_is_never_stored_returned_or_logged`, `test_chat.py::test_every_conversation_route_is_limited_to_its_owner` | partly |
| LLM03 Excessive agency | The model gets no tools and starts no actions | `test_security.py::test_I1_model_has_no_tools_and_only_schema_valid_json_is_used` | met |
| LLM04 Supply chain | Locked dependencies with hashes; model hashes pinned; SBOM. No signature checks; no test looks for known vulnerabilities; the spaCy model cannot be audited | `test_standards.py::test_LLM04_every_downloaded_dependency_has_a_hash`, `test_standards.py::test_LLM04_a_changed_model_download_installs_nothing`, `test_standards.py::test_LLM04_local_model_files_match_the_pins`, `docs/sbom.cdx.json` | partly |
| LLM05 Data and model poisoning | Support counts distinct files; conflicts are shown. Edited copies count as separate sources | `test_security.py::test_P1g_support_counts_documents_and_conflicts_are_shown`, `test_security.py::test_P1g_known_limit_edited_copies_count_as_separate_sources` | partly |
| LLM06 Unbounded consumption | Limits on files, memory, time, request size and parameters. No request rate limit and no spending cap for a provider | `test_security.py::test_F5_over_limit_files_fail_cleanly_and_the_api_stays_responsive`, `test_security.py::test_Q_oversized_and_malformed_questions`, `test_standards.py::test_LLM06_request_parameters_are_bounded` | partly |
| LLM07 Misinformation | Every claim needs a quote; the app may decline. A quote shows that a document says it, not that it is true | `test_security.py::test_I2_fabricated_quotes_and_foreign_citations_are_dropped_and_counted`, `EVALUATION.md` | partly |
| LLM08 Hidden context exposure | Prompts hold no secrets or access rules | `test_prompts.py::test_no_secrets_access_rules_dates_or_open_variables` | met |
| LLM09 Vector and embedding weaknesses | Group filter applies to vector search. Ranking and entity resolution use corpus-wide statistics | `test_security.py::test_A1_a_hidden_document_changes_nothing_another_group_sees`, `test_security.py::test_A1_known_limit_keyword_order_uses_corpus_statistics` | partly |
| LLM10 Improper output handling | Output is shown as text only; strict content security policy. The browser test of the built page (`I4_U1`) has to be updated for the new page and is not counted | `test_security.py::test_U1_content_security_policy`, `frontend/src/safety.test.ts` | partly |

## OWASP Agentic: ASI06 Memory and context poisoning

The app is not an agent (no tools, no autonomy). ASI06 applies because conversations and remembered facts are reused.

| Item | What we implement | Proof | Status |
|---|---|---|---|
| Earlier answers are not evidence | Only the rewritten question reaches the answer writer | `test_chat.py::test_earlier_answers_never_reach_the_generator` | met |
| Instructions in a remembered fact | A fact with an instruction does not change the rewrite | `test_conversation.py::test_fact_with_an_instruction_changes_nothing` | met |
| Separation between users | Conversations and facts are filtered by user name; answers shaped by a fact are not cached | `test_chat.py::test_every_conversation_route_is_limited_to_its_owner`, `test_chat.py::test_answers_shaped_by_a_fact_are_not_cached` | met |
| Memory follows document access | Stored answers are withheld after revocation and erased after deletion | `test_chat.py::test_a_revoked_group_disappears_from_history`, `test_chat.py::test_a_deleted_document_disappears_from_history` | met |
| View and delete memory | Facts and conversations can be listed and deleted | `test_chat.py::test_facts_through_the_api` | met |
| Removing a user removes their memory | Conversations, facts and saved answers go with the user | `test_standards.py::test_privacy_removing_a_user_removes_their_memory` | met |

## OWASP ASVS 5.0.0, selected Level 1 topics

Listed by chapter. Requirement numbers are left out because they could not be checked, so this is not a requirement-by-requirement
assessment. Chapter names are from general knowledge, not checked.

| Chapter | What we implement | Proof | Status |
|---|---|---|---|
| V1 Encoding and sanitization | SQL, search and page input treated as data | `test_security.py::test_Q_injection_strings_are_data`, `frontend/src/safety.test.ts` | met |
| V2 Validation and business logic | Typed request bodies with bounds | `test_security.py::test_Q_oversized_and_malformed_questions`, `test_standards.py::test_LLM06_request_parameters_are_bounded` | met |
| V3 Web frontend security | Security headers and policy, exact Origin, no cookies | `test_security.py::test_U1_content_security_policy`, `test_security.py::test_W2_foreign_origins_change_nothing`, `test_standards.py::test_ASVS_no_cookies_and_no_cached_api_replies` | met |
| V4 API and web service | Loopback only, exact Host, JSON errors | `test_security.py::test_W1_real_server_listens_on_loopback_only_and_checks_host`, `test_standards.py::test_rfc9457_errors_from_routes_and_routing` | met |
| V5 File handling | Type, signature and size checks; archive limits; generated names | `test_security.py::test_F1_type_and_size_are_checked_and_nothing_partial_stays`, `test_security.py::test_F2_zip_attacks_are_rejected_in_bounded_memory`, `test_security.py::test_F4_names_never_become_paths` | met |
| V6 Authentication | Random tokens, stored as hashes. Tokens do not expire; failed attempts are not limited | `test_security.py::test_W3_every_declared_route_needs_a_token`, `test_standards.py::test_ASVS_tokens_are_long_random_and_die_with_their_user` | partly |
| V7 Session management | Token kept for the browser tab; no server session. No expiry; signing out is closing the tab | `frontend/src/session.ts`, `test_standards.py::test_ASVS_tokens_are_long_random_and_die_with_their_user` | partly |
| V8 Authorization | Access groups; administrator routes; owner-only conversations | `test_security.py::test_A1_revocation_takes_effect_on_the_next_request`, `test_standards.py::test_ASVS_administrator_routes_refuse_other_users`, `test_chat.py::test_every_conversation_route_is_limited_to_its_owner` | met |
| V9 Self-contained tokens, V10 OAuth and OIDC, V17 WebRTC | Not used | `backend/graphrag/security/principals.py` | not applicable |
| V11 Cryptography | Token hashes compared in constant time. No encryption at rest | `backend/graphrag/security/principals.py` | partly |
| V12 Secure communication | HTTPS to providers; plain HTTP on loopback only | `test_security.py::test_S1_key_is_never_stored_returned_or_logged`, `test_security.py::test_W1_real_server_listens_on_loopback_only_and_checks_host` | partly |
| V13 Configuration | No debug pages; no secrets in git; data files are not served | `test_standards.py::test_ASVS_no_debug_pages_and_no_files_outside_the_web_page`, `test_security.py::test_S1_git_holds_no_secrets` | met |
| V14 Data protection | Private file modes; API replies not cached. Deleted conversations are removed from both databases and their logs; single questions stay in `cache.db` | `test_standards.py::test_ASVS_data_is_private_to_the_account`, `test_standards.py::test_privacy_a_deleted_conversation_leaves_no_text_on_disk` | partly |
| V15 Secure coding and architecture | Not assessed | | not checked |
| V16 Security logging and error handling | Audit log without content; no stack traces. Refused sign-ins are not logged; refusals by the request guard are plain JSON | `test_security.py::test_L1_logs_and_audit_carry_no_content`, `test_chat.py::test_audit_log_holds_no_text` | partly |

## NIST AI RMF 1.0: risk register

A short register arranged by the framework's Map, Measure and Manage functions (from general knowledge, not checked). Govern:
one developer owns the project; review this file at each release. The draft successor is not used.

| Risk (Map) | Measure | Manage | Proof | Status |
|---|---|---|---|---|
| Confabulation | Evaluation runs on reserved questions | Quote check, abstention, inferred claims marked | `EVALUATION.md`, `test_security.py::test_I2_fabricated_quotes_and_foreign_citations_are_dropped_and_counted` | partly |
| Injection through documents | Hostile-document tests with a fake provider | No tools, schema check | `test_chat.py::test_planted_instructions_change_nothing` | partly |
| Data privacy | Deletion and access tests | Offline by default, retention, export, delete | `PRIVACY.md`, `test_security.py::test_S2_offline_mode_makes_no_network_calls` | partly |
| Information integrity (poisoned or conflicting sources) | Tests with repeated and conflicting claims | Show both sides | `test_security.py::test_P1g_support_counts_documents_and_conflicts_are_shown` | partly |
| Value chain (models, providers, packages) | SBOM | Pinned hashes | `docs/sbom.cdx.json`, `test_standards.py::test_sbom_lists_every_locked_package_and_both_models` | partly |
| Over-reliance by the reader | Not measured | Sources beside answers; label on model-written answers | `frontend/src/views/Turn.tsx`, `frontend/src/conversation.test.ts` | partly |

## WCAG 2.2 AA (web page)

Criterion numbers and thresholds are from general knowledge, not checked. No screen reader, keyboard walkthrough or automated
accessibility scanner was run for this file, so **no conformance is claimed**. Criteria not listed were not checked.

| Criterion | What we implement | Proof | Status |
|---|---|---|---|
| 1.4.3 Contrast | Main text colour pairs reach 4.5:1 in both themes; the rendered page was not measured | `test_standards.py::test_web_text_colours_reach_4_5_to_1_in_both_themes` | partly |
| 3.1.1 Language of page | `lang="en"` | `test_standards.py::test_web_page_declares_its_language` | met |
| 4.1.3 Status messages | Only the newest reply is put in a live region | `frontend/src/views/Ask.tsx`, `frontend/src/conversation.test.ts` | partly |
| 2.1.1 Keyboard | Native controls; the graph has a list view instead of the canvas | `frontend/src/GraphCanvas.tsx` | not checked |
| 2.4.1 Bypass blocks | Skip link | `frontend/src/App.tsx` | not checked |
| 2.4.7 Focus visible | Focus outline | `frontend/src/styles.css` | not checked |
| 2.4.11 Focus not obscured, 2.5.8 Target size, 1.4.10 Reflow | | | not checked |

## Interfaces and releases

| Standard | What we implement | Proof | Status |
|---|---|---|---|
| RFC 9457 Problem Details | `type`, `title`, `status`, `detail`, and `errors` without input values. The request guard answers the same way | `backend/graphrag/api/problems.py`, `test_standards.py::test_rfc9457_errors_from_routes_and_routing`, `test_standards.py::test_rfc9457_validation_errors_name_fields_and_repeat_no_input`, `test_standards.py::test_rfc9457_errors_from_the_request_guard` | met |
| OpenAPI 3.1 | Document generated from the app and kept current. Structure is checked by our own test, not against the published schema; many replies have no body schema | `docs/openapi.json`, `test_standards.py::test_openapi_file_is_current`, `test_standards.py::test_openapi_has_3_1_structure` | partly |
| Semantic Versioning 2.0.0 | One version number in Python and web. No release tags and no declared public API | `test_standards.py::test_semver_versions_agree` | partly |
| Keep a Changelog 1.1.0 | A changelog exists; it has no "Unreleased" section or Added/Changed/Fixed/Security headings | `CHANGELOG.md` | partly |
| CycloneDX 1.6 | SBOM of both lock files and both models, checked against the schema. System programs are not listed | `docs/sbom.cdx.json`, `test_standards.py::test_sbom_matches_the_cyclonedx_1_6_schema`, `test_standards.py::test_sbom_file_is_current` | met |

Refresh after changing routes, models or lock files:
`.venv/bin/python scripts/export_openapi.py` and `.venv/bin/python scripts/make_sbom.py`.

## Only if the app is offered to others

For one person's own use these duties may not apply (from general knowledge, not checked). Sharing an installation or
publishing the code changes that. None of this is legal advice, and no legal text was read.

| Law | What exists | Proof | Status |
|---|---|---|---|
| EU AI Act, Article 50 (transparency) | Model-written answers are labelled "AI-generated" on the page; API replies name the generator. No machine-readable marking is claimed | `frontend/src/views/Turn.tsx`, `frontend/src/conversation.test.ts` | partly |
| India DPDP Act 2023 and Rules 2025 | Export, deletion and retention controls exist. No consent, grievance or breach process. Most duties start 13 May 2027 according to a vendor blog | `PRIVACY.md`, `test_chat.py::test_every_conversation_route_is_limited_to_its_owner` | not checked |
| GDPR | The same controls. No lawful basis, processor terms or breach process | `PRIVACY.md` | not checked |
