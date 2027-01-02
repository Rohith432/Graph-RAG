# User guide

Start the app (see the [README](../README.md)) and open the link it prints. The link carries your access token.

**Documents.** Drop files in, choose an access group, and watch the stages. Supported: PDF, scanned PDF, DOCX, DOC, PPTX, XLSX, CSV,
TXT, Markdown, HTML, JSON, XML, source code and images with text. Uploading a changed file under the same name updates it.
Deleting shows first what will disappear and what other documents still support.

**Ask.** Each question adds to a conversation, so a follow-up such as "and who leads it?" works. When the app fills in what you left
out or repairs your spelling, it shows *Searched for:* with the question as it was read. Short forms such as "when to harvest rice" are fine.
If a word was read wrongly, put it in quotation marks and it is left alone. Every question searches the documents again; earlier answers are never used as
evidence. If a message could mean several things, the app asks you, sometimes with buttons to choose from.

| You see | It means |
|---|---|
| A plain statement with a number | One quote states it. The number opens the passage with the quote highlighted |
| "Inferred" | Several quotes were combined; each step is listed |
| Two values side by side | Documents disagree; both are cited |
| No answer | The evidence was too weak, or you named something the documents do not contain |
| "You told me" | Something you asked the app to remember. It helps to understand the question and is not evidence |
| "This answer was removed" or "hidden" | A document behind it was deleted, or you no longer have access to it |
| "AI-generated, check the sources" | A language model wrote the wording. Offline answers are sentences from your documents |

*Search details* under an answer holds the supporting passages and the search method. They last until you reload the page.
Leave the search method on *Auto*; to change it, open *Search method* under the question box.

**Conversations.** The list is at the side, or behind the *Conversations* button on a phone. There you can start, rename and delete
conversations. They are kept on this computer and deleted a number of days after the last question; the number is shown under the
question box. Tick *Single question* to ask without adding to a conversation: earlier questions are then not used either. Its result
can still be in the saved results that make repeated questions faster, unless you clear *Reuse saved results*.

**Remembered.** Write "remember that my team is Platform" to have something remembered. Nothing is remembered without asking.
*Remembered and your data* lists these facts and deletes them one by one. It can also export everything as JSON, and delete all
conversations and remembered facts at once.

**Graph.** Search for a name, filter by type, click an item to see its quotes. *Possible duplicates* are names the app did not dare
to merge. Entities without relationships are hidden until you tick the box. The List view works with a keyboard and screen reader.

**Inspect.** How a question of the open conversation was understood (what kind of message, what it looked for, how it was rewritten)
and what happened, step by step with times; conflicts; communities. *See each step* under an answer opens it for that question.
Administrators also see saved results and token use.

**Offline or cloud.** The header says which. Offline answers are sentences taken from your documents, so they are less fluent
and miss more. With a provider key, your messages and passages from the documents are sent to that provider.
