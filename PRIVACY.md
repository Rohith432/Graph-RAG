# Privacy: where your data goes

A plain description of what this program does, as of 2027-01-02. It is not legal advice and not a privacy notice for a
service. If you let other people use your installation, you are responsible for what happens to their data.

## What is stored, and where
Everything is in the `data/` folder on your computer (or `GRAPHRAG_DATA_DIR`). Only your computer account can read the files.
**Nothing is encrypted**: anyone who can use your account, or read the disk, can read them.

| File | Holds |
|---|---|
| `files/` | The original documents you added, under random names |
| `graphrag.db` | Document names and text, the graph and quotes, conversations (questions, answers, quotes), remembered facts, job list, users (token hashes only), token usage, audit log (user name, action, ids; no text) |
| `cache.db` | Saved work: document text and extraction results, search results and answers **including the questions**, numeric fingerprints (embeddings) of text |
| `admin.token` | The administrator's access token |
| backups | Wherever you put them (`make backup` uses `data/backups/`) |

Your provider key stays in `.env` or the environment. The browser keeps the access token until you close the tab, and your
light or dark choice. Web addresses in your browser history can contain a conversation id, not its text. The program's log
messages carry ids and error types, not text.

## How long

| Data | Kept |
|---|---|
| Documents | Until you delete them |
| Conversations | 30 days after the last message (`GRAPHRAG_CONVERSATION_DAYS`; `0` keeps them). Removed when the program starts and while it is idle, so not while it is stopped |
| Remembered facts | Until you delete them |
| Saved answers in the cache | Reused for at most a day; the entry can stay on disk longer |
| Saved search results and extraction results | No time limit; oldest are dropped when the cache passes 512 MB |
| Job list, token usage, audit log | No automatic deletion (deleting a document removes its file name from the job list) |
| Backups | Until you delete the file |

## What leaves your computer
**By default, nothing you added or asked.** With the provider `offline` and a local embedder, the program makes no network
calls. Setting it up does download packages and models, which sends none of your data.

**If you set a cloud provider** (`GRAPHRAG_PROVIDER`), it receives, over HTTPS:
- the text of your documents, when they are indexed;
- names, statements and quotes, to summarise groups in the graph;
- your questions, once to rephrase them and once with the passages found for them;
- in a conversation, possibly your message, earlier questions and earlier answers, to understand a follow-up; remembered
  facts only when your message speaks about you ("my", "we" and so on).

**If you set `GRAPHRAG_EMBEDDER=openai`**, passages and questions go to OpenAI even when the provider is `offline`.

The top of the page says when text goes to a cloud service. What the provider keeps, and for how long, is set by your
agreement with it; this program cannot delete it there.

## See it and export it
- Documents and their text: the *Documents* page.
- Conversations and remembered facts: the *Ask* page. *Remembered and your data* exports your own as JSON
  (API: `GET /api/conversations/export`).
- Everything, including original files: `make backup`. The backup holds all users' data.

## Delete it
- **A document:** *Documents*, then *Delete*. Its text, facts, cached results and the stored answers that rest on it go.
- **One conversation, or all of yours with your facts:** on the *Ask* page. Saved search results and answers of your
  conversations go too.
- **A user:** `python -m graphrag.cli user remove NAME` deletes their conversations, facts and saved answers as well.
- **Everything:** stop the program and `rm -rf data`. Delete your backups too.

## What deletion does not reach
- **Numeric fingerprints of questions** (embeddings) can stay in `cache.db` until they are dropped for space. They hold no
  words, but somebody who guesses a question could check whether it was asked.
- **Your own words stay until you delete the conversation.** Deleting a document does not remove names you typed in questions, titles or
  remembered facts. Deleting a fact does not remove the messages in which you stated or used it.
- **Backups keep what you deleted**, and restoring one brings it back.
- Files are removed, not overwritten, so a disk can still hold traces. More limits are in [SECURITY.md](SECURITY.md).
- **A single question** (not part of a conversation) is not added to your history, but its text can be in `cache.db`, and
  deleting conversations does not remove it. To remove it, stop the program and delete `data/cache.db`, `cache.db-wal` and
  `cache.db-shm`; a new cache is made.

## Others on the same installation
Other users of the web page cannot see your conversations or facts. Whoever has access to the computer account that runs the
program, including its administrator, can read everything in `data/`.
