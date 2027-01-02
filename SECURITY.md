# Security

Reviewed and tested on 2027-01-01 (Linux, Python 3.13). The tests are in `backend/tests/test_security.py`, run against the
real composition root and HTTP app: `.venv/bin/python -m pytest backend/tests/test_security.py`. Test names start with the
control id. The review was done inside the project; there has been no external audit.

## Threat model

**Protected:** documents, questions, the derived graph, the provider key.

**Considered:** hostile files and text inside documents; websites open in the same browser (cross-origin requests, DNS
rebinding); users of this installation reading groups they are not in; a model that returns wrong or manipulated output;
a hostile backup file.

**Out of scope:** other programs running under your account (they can read the data directory, `.env` and `admin.token`);
encryption at rest; exposure to a network, which is not supported; response-time differences; what a cloud provider does
with text sent to it.

## Controls

All rows passed on 2027-01-01. "Limit" refers to the next section.

| Id | Control | What the test shows |
|---|---|---|
| I1 | No tools for the model; schema-checked JSON only | Tool calls and extra fields are refused, nothing is stored |
| I2 | Quotes must be in the cited, retrieved passage | Fabricated quotes and foreign labels are dropped and counted |
| I3 | Random delimiter per request | Delimiters inside documents stay inside the data block |
| I4, U1 | Answers, names and file names are shown as text; CSP without `unsafe` | In Chromium: no script ran, no external request was made |
| P1g | Support counts distinct files; conflicts are shown | 20 repeats count once; both CEO claims appear. Limit 6 |
| P2g | Deletion removes everything derived | No sentinel in any database, WAL, cache value or stored file, offline and with a provider. Limit 7 |
| F1, F4 | Type, signature, size; generated file names | Renamed executables and oversize files leave nothing; names never become paths |
| F2, F3 | Zip limits counted while inflating; no DTD or entities | 600 MB bomb, false header, traversal, nesting and XXE in docx, xlsx, pptx refused |
| F5 | Page, pixel, text, memory and time limits; PDFs and images are parsed in a child process | Refused cleanly; a 3 MB PDF that took 4.1 GB is stopped at the child's 1.5 GB cap while the server grows by less than 100 MB; the API answers while a job runs. Limit 2 |
| F6 | LibreOffice, Tesseract and the PDF and image parsers run without network, keys, or access to your files | Foreign files, sockets and parent environment unreachable; killed with children on timeout. Limits 3, 4 |
| F7 | docx, xlsx, pptx need no LibreOffice | They ingest with no converter available |
| A1 | Access groups filter before retrieval, counting and summarising | One group's view of the tested read endpoints and all 7 modes is identical before and after another group adds a document. Revocation applies to the next request. Limits 1, 5 |
| W1 | Loopback only, exact Host | Kernel lists one listener, on 127.0.0.1; other hosts get 400 |
| W2, W3 | Exact Origin for changes; token for every API route except health | Foreign origins get 403 and change nothing; no token gets 401 |
| S1 | Key only in the request header to the provider's host | Absent from logs, API, data directory; no key-shaped string in tracked files |
| S2 | Offline mode is silent | Ingestion and all modes work with no network interface, and no connection was attempted |
| L1 | Logs and audit hold ids and counts | No document text, question or file name, also after errors |
| B1 | Private, checked backups | Mode 0600; 9 hostile archives refused without changing data |
| Q | SQL, FTS and oversized input | Hostile strings are treated as data; over-long questions are refused |

## Known limits

1. **Entity resolution uses the whole corpus.** A hidden document can decide that two names you can see are one entity (or
   which type an entity has). That can change counts, links and even turn an abstention into an answer. In the test none of
   the hidden document's own words appeared. An entity id is a hash of its full name, so a reader who guesses a hidden full
   name of a visible abbreviation can confirm it. Use separate data directories when groups must not influence each other.
2. **Office, HTML, XML and text files are still parsed inside the server**, without a memory cap; only their size limits
   apply. The time limit (15 minutes per document) is checked between blocks and table rows, so one long library call can
   overrun it. PDFs and images are parsed in a child process (1.5 GB, 10 minutes) and were fixed on 2027-01-01; before that,
   a 3 MB PDF reached 4.1 GB in the server.
3. **PDF parsing and OCR fall back to running without the full sandbox** where user namespaces or Landlock are missing
   (probably inside Docker; not tested, no Docker here). Memory and time limits still apply, but a parser exploit would then
   have your account's rights. Legacy `.doc` is refused in that case.
4. **The sandbox is not a virtual machine.** It can read `/etc` and `/usr`, sees command lines of other processes, and has
   no system-call filter. Do not run the program as root: `/etc/shadow` is then readable to a converter.
5. **Shared signals.** The index version covers all groups, so it shows that others are active (cache statistics and the usage
   ledger are for administrators only). A reader can use timing to check whether a guessed text was already processed.
   Keyword ranking uses word statistics of the whole corpus, which can change the order of visible passages.
6. **Poisoning.** A quote proves that a document says something, not that it is true. Slightly edited copies of one file
   count as separate sources.
7. **After deletion:** vectors of names and questions stay in the cache under the SHA-256 of their text until the embedding
   cache is cleared. A read in progress can keep old pages on disk until it ends. Files are unlinked, not overwritten.
   **Backups keep deleted documents**, and restoring one brings them back with the users of that time. Backups are not
   signed: restore only your own.
8. **Prompt injection is not solved.** Controls I1 to I3 limit what it can do; a document can still bias wording or
   selection. Real providers were never called, because no key was available.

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
