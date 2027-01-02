# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions: [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Questions are understood before the search: spelling, wrapping words, short forms, other wordings, and two-step questions. The page shows how a
  question was read.
- A local answer model that chooses a sentence when the rules find none. Run `make setup` again to download it (91 MB).
- A third evaluation set with messy questions (`evaluation/suite_c`).
- Conversations: follow-up questions, questions back, remembered facts, export, retention and deletion.
- Intent classification, and direct answers to list, count and comparison questions.
- Versioned system prompts with a check that a changed prompt gets a new version.
- STANDARDS.md, PRIVACY.md, an OpenAPI description and a software bill of materials.
- "We" and "the company" can refer to the name in the document title.

- Lists and counts are also read from tables, bullet lists and sentences, not only from the graph.
- `graphrag user rotate NAME` replaces a leaked token.
- A second evaluation set (`evaluation/suite_b`), a `lists` evaluation command and `--suite PATH`.

### Changed
- Offline extraction reads more sentence forms and "key: value" records. Commands and question types are recognised in more varied wording.
- Errors use RFC 9457 `application/problem+json`; the message is still in `detail`.
- Names are merged within an access group only, so hidden documents no longer influence what others see. Existing data is upgraded at start.

### Fixed
- An answer could quote a fact about another company or person; a quote now has to be about the asked subject.
- A document title in an answer could be taken for the topic of the next question.
- Office, HTML, XML and other files are read in a limited child process, as PDFs already were.
- Text of deleted documents could remain in unused parts of the database file.

## [0.1.0] - 2027-01-02
First version: document reading for 14 kinds of file, entity and relationship extraction with quotes, knowledge graph with conflicts and
communities, keyword, vector, local, multi-hop and global search, cited answers, a multi-layer cache, web interface, command line,
benchmarks, security tests.

### Fixed
- Adding many files re-derived the whole graph after each one. 1000 short documents now take 55 s instead of 236 s.
- Results could differ slightly between two indexes of the same files, because ties were broken by random ids.
- A planted instruction could be quoted as an answer.
- A 3 MB PDF could use 4.1 GB of memory; PDFs and images are now read in a limited child process.
- Text of deleted documents stayed in the cache.
- Job details could reveal whether a name existed in a hidden group.
- Saving a document in the middle of a question could return an error.
- Graph ranking pushed good text matches out of the top results.
