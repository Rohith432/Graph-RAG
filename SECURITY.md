# Security

Reviewed and tested on 2027-01-01 (Linux, Python 3.13). The tests are in `backend/tests/test_security.py`, run against the
real composition root and HTTP app: `.venv/bin/python -m pytest backend/tests/test_security.py`. Test names start with the
control id. The review was done inside the project; there has been no external audit.

Conversations and remembered facts were reviewed on 2027-01-02, in `backend/tests/test_security_chat.py` (rows C1 to C7). Three
defects found there are still open: limit 9.

## Threat model

**Protected:** documents, questions, conversations, remembered facts, the derived graph, the provider key.

**Considered:** hostile files and text inside documents; websites open in the same browser (cross-origin requests, DNS
rebinding); users of this installation reading groups they are not in; a model that returns wrong or manipulated output;
a hostile backup file.

**Out of scope:** other programs running under your account (they can read the data directory, `.env` and `admin.token`);
encryption at rest; exposure to a network, which is not supported; response-time differences; what a cloud provider does
with text sent to it.

## Controls

Rows I1 to Q passed on 2027-01-01, rows C1 to C7 on 2027-01-02. "Limit" refers to the next section.

| Id | Control | What the test shows |
|---|---|---|
| I1 | No tools for the model; schema-checked JSON only | Tool calls and extra fields are refused, nothing is stored |
| I2 | Quotes must be in the cited, retrieved passage | Fabricated quotes and foreign labels are dropped and counted |
| I3 | Random delimiter per request | Delimiters inside documents stay inside the data block |
| I4, U1 | Answers, names and file names are shown as text; CSP without `unsafe` | In Chromium: no script ran, no external request was made |
| P1g | Support counts distinct files; conflicts are shown | 20 repeats count once; both CEO claims appear. Limit 6 |
| P2g | Deletion removes everything derived | No sentinel in any database, WAL, cache value or stored file, offline and with a provider. Limit 7 |
| F1, F4 | Type, signature, size; generated file names | Renamed executables and oversize files leave nothing; names never become paths |
| F2, F3 | Zip limits counted while inflating; no DTD or entities; bounded XML names | 600 MB bomb, false header, traversal, nesting and XXE in docx, xlsx, pptx refused; 3 million distinct element names are refused while the server grows by less than 100 MB |
| F5 | Page, pixel, text, memory and time limits; files are parsed in a child process (limit 2) | Refused cleanly; a 3 MB PDF that took 4.1 GB is stopped at the child's 1.5 GB cap while the server grows by less than 100 MB; the API answers while a job runs. Memory-heavy docx, xlsx, XML and HTML are refused while the server grows by less than 150 MB and keeps answering (2027-01-02). Limit 2 |
| F6 | LibreOffice, Tesseract and the parsers run without network, keys, or access to your files | Foreign files, sockets and parent environment unreachable; killed with children on timeout. Limits 3, 4 |
| F7 | docx, xlsx, pptx need no LibreOffice | They ingest with no converter available |
| A1 | Access groups filter before retrieval, counting and summarising | One group's view of the tested read endpoints and all 7 modes is identical before and after another group adds a document. Revocation applies to the next request. Limits 1, 5 |
| W1 | Loopback only, exact Host | Kernel lists one listener, on 127.0.0.1; other hosts get 400 |
| W2, W3 | Exact Origin for changes; token for every API route except health | Foreign origins get 403 and change nothing; no token gets 401 |
| S1 | Key only in the request header to the provider's host | Absent from logs, API, data directory; no key-shaped string in tracked files |
| S2 | Offline mode is silent | Ingestion and all modes work with no network interface, and no connection was attempted |
| L1 | Logs and audit hold ids and counts | No document text, question or file name, also after errors |
| B1 | Private, checked backups | Mode 0600; 9 hostile archives refused without changing data |
| Q | SQL, FTS and oversized input | Hostile strings are treated as data; over-long questions are refused |
| C1 | Conversations and facts belong to one user | Another user, and an administrator, get the same 404 for a real id as for an invented one on every route and in `POST /query`; saved answers of a conversation are not served to others |
| C2 | Conversations follow document access | Six dialogues (rewriting, questions back, lists, counts, comparison, themes, recall) give a user the same replies before and after a hidden document arrives. After a revoked group, a deletion or an edit its text is gone from history and export, except limit 9. A group given back restores the answers |
| C3 | Deletion reaches conversations | Deleted conversation, all of them, expiry and user removal leave no word in any file of the data directory, also when it happens while a question is answered. Limits 7, 10 |
| C4 | Text that gives orders | "Remember that ..." in a document stores nothing; planted orders in documents and facts change no rights, route or answer; with a provider they stay inside the data block |
| C5 | Rewrites and intents from a model are checked | Names the reader cannot see, over-long text, markup and wrong types fall back to the local method; a hostile intent stored or deleted no fact in the tested messages. Limits 8, 9 |
| C6 | Requests on the new routes | Foreign Origin 403, foreign Host 400, no token 401, nothing changed; the export is an attachment with `no-store` and `nosniff`; errors repeat no input; 50 facts per user |
| C7 | Databases from before conversations | One made by the earlier release keeps all documents, passages, users, jobs and files; deletion then leaves no trace |

## Known limits

1. **Names are merged within an access group, never across** (since 2027-01-02). The graph is derived from each group's
   documents separately, so a hidden document cannot change which visible names are one entity, an entity's type or id, or how
   dated facts are divided. The price: a reader of several groups can see one thing as two entities, when only one of the
   groups has the text that connects its names.
2. **Not everything is parsed in the child.** Every format is parsed there (1.5 GB, 10 minutes) except `.txt` and
   Markdown files of up to 8 KB, which the server parses itself: starting a child takes about 0.2 s. Their size bounds the
   memory (under 50 MB in the worst shapes tested) and, in those shapes, the time (under 3 s, without a CPU limit). The
   upload check stays in the server too: it decodes text files and inflates every zip entry. It is bounded by the size
   limits but is not flat: one 190 MB XML attribute, which passes it, made the server grow by 380 MB. The parsed text,
   at most 5 million characters and 200,000 blocks, is held and chunked in the server. A legitimate file that needs more
   than 1.5 GB to parse is refused.
3. **Parsing and OCR fall back to running without the full sandbox** where user namespaces or Landlock are missing
   (probably inside Docker; not tested, no Docker here). Memory and time limits still apply, but a parser exploit would then
   have your account's rights. Legacy `.doc` is refused in that case.
4. **The sandbox is not a virtual machine.** It can read `/etc` and `/usr`, sees command lines of other processes, and has
   no system-call filter. Do not run the program as root: `/etc/shadow` is then readable to a converter.
5. **Shared signals.** The index version covers all groups, so it shows that others are active (cache statistics and the usage
   ledger are for administrators only). A reader can use timing to check whether a guessed text was already processed. Users
   with the same groups share saved answers to single questions, and with a provider all users share saved intents: the reply
   shows a cache hit, or no usage, when somebody asked exactly the same within a day.
   Keyword ranking uses word statistics of the whole corpus, which can change the order of visible passages.
6. **Poisoning.** A quote proves that a document says something, not that it is true. Slightly edited copies of one file
   count as separate sources.
7. **After deletion:** vectors of names and questions stay in the cache under the SHA-256 of their text until the embedding
   cache is cleared. A read in progress can keep old pages on disk until it ends. Files are unlinked, not overwritten.
   **Backups keep deleted documents**, and restoring one brings them back with the users of that time. Backups are not
   signed: restore only your own. Before 2027-01-02, rebuilding the graph could leave text of documents deleted later in free
   pages of `graphrag.db`; stop the program and run `VACUUM` on that file once to remove what is left.
8. **Prompt injection is not solved.** Controls I1 to I3 limit what it can do; a document can still bias wording or
   selection. A model can also write any short question back to the user, for example one that asks for a password; it is shown
   as plain text. Real providers were never called, because no key was available.
9. **Stored conversations can keep three things after a group is revoked or a document is deleted or edited** (open defects, each
   with a test marked `xfail`). (a) A question back such as "Do you mean X or Y?" after a question that found no answer keeps
   the full names. (b) The list of names that a follow-up carried over (`rewrite.carried`) keeps a full name when the user had
   typed its short form. (c) With a provider, a sentence can repeat a detail from a passage that the model was shown but did
   not cite; that answer does not go with the passage. Deleting the conversation removes all three.
10. **What the user typed stays until the conversation is deleted.** Deleting a document does not remove names from questions,
   titles or remembered facts. Deleting a fact does not remove it from the messages that stated or used it; the reply to
   "forget ..." says so. A single question outside a conversation can stay in `cache.db` until the cache is cleared. An
   installation has no limit on the number of conversations: 1,500 with 2,000 turns were listed in 0.1 s and exported in 0.3 s.

## Dependencies

| Check | Result on 2027-01-01 |
|---|---|
| `pip-audit` with the PyPI service | One finding: Pillow 13.0.0, CVE-2026-137940, no fixed release. It is a crash in `ImageMath`, which neither the app nor its document parsers use (tested). `make check` fails until it is fixed or ignored |
| `pip-audit` with OSV | Not run: the service was unreachable |
| spaCy model `en-core-web-md` | Not auditable: it is not on PyPI |
| `npm audit` | 0 findings |
| LibreOffice 24.2.7, Tesseract 5.3.4 | Not checked against advisories. Treat LibreOffice as exploitable and keep it updated |

## Reporting

Use "Report a vulnerability" under the repository's Security tab if it is available. Otherwise open an issue that asks for
a private contact and contains no details. Never attach real documents, tokens or keys.
