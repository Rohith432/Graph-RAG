"""Fixed replies for messages that need no search. Built from facts about the app and the user's own words, never from documents."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from ..generation.text import squash, terms
from ..ingestion.safety import TYPES
from ..models import Answer, Turn, UserFact

GENERATOR = "app"
MAX_QUESTIONS = 5

_POLITE = r"(?:(?:please|pls|plz|ok(?:ay)?|hey|hi|so|and|also|can you|could you|would you|will you|i want you to|i'd like you to)[\s,]+)*"
_REMEMBER = re.compile(
    rf"^\W*{_POLITE}(?:please\s+)?(?:remember|remeber|rember|memori[sz]e|note|make a note|take a note|keep in mind|bear in mind|save|store|don['’]?t forget|do not forget)\b"
    r"(?:\s+(?:down|this|that|of|the fact|for me|for later))*\s*[:,-]?\s*",
    re.I,
)
_REMEMBER_LAST = re.compile(
    r"[\s,.;:!-]*(?:(?:please|pls|so|and|can you|could you)[\s,]+)*(?:remember|memori[sz]e|note|keep|store|save)\s+(?:this|that|it)\b"
    r"(?:\s+(?:in mind|in your \w+|stored|down|for (?:me|later|next time)|please))*\W*$",
    re.I,
)
_FOR_LATER = re.compile(
    r"^\W*(?:(?:just )?(?:so|in case) (?:that )?you know(?: (?:for|in) [\w ]{1,20})?|for (?:future reference|your information|later)|fyi|btw)\b\s*[:,-]?\s*",
    re.I,
)
_PLEASE = re.compile(r"[\s,]+(?:please|pls|plz|thanks|thank you)(?=\W*$)", re.I)
_FORGET = re.compile(
    rf"^\W*{_POLITE}(?:please\s+)?(?:forget|delete|remove|erase|clear|stop remembering|don['’]?t remember)\b"
    r"(?:\s+(?:about|that|this|it|the fact|what i (?:said|told you|asked you to remember)|what you (?:know|remember)|my note|the note))*\s*[:,-]?\s*",
    re.I,
)
_EVERYTHING = re.compile(
    r"^(?:everything|all|(?:all )?(?:of )?(?:my|the|your|those|these) (?:facts|notes|memor(?:y|ies)))\b"
    r"(?:\s+(?:about me|(?:that )?(?:you (?:know|remember)|i (?:said|told you)|i asked you to remember)|of it|facts|notes|memories|the|my|about|please))*\W*$",
    re.I,
)
_WHOLE_CHAT = re.compile(r"\b(?:chats?|conversations?|history|threads?)\b", re.I)
# In a request to forget that no rule recognised: words for all facts, and words that say nothing about which one.
_ALL_FACTS = re.compile(
    r"\b(?:everything|all|any(?:thing)?|nothing|none|whatever|whole|every|memory|clean|blank|empty|zero|scratch)\b", re.I
)
_NOT_ABOUT_A_FACT = re.compile(
    r"\b(?:forget|unlearn|delete|remove|erase|clear|drop|scrap|strike|discard|take|keep|hold|want|need|longer|more|please|say|said|tell|told|know|remember"
    r"|memory|notes?|notice|reminder|facts?|saved?|stored?|list|things?|mention(?:ed)?|ask(?:ed)?|everything|all|any(?:thing)?|whatever|you|your|off|out|away)\b",
    re.I,
)
_YES = r"yes|yep|yeah|yup|sure|ok(?:ay)?|of course|certainly|definitely|absolutely|please do|do it|do so|do that|go ahead|confirm(?:ed)?"
_AGREES = {  # "forget it" can mean "never mind", so it does not count
    gate: re.compile(rf"\W*(?:(?:{_YES}|{verbs})\b\W*)(?:(?:{_YES}|{verbs}|please|thanks|thank you)\b\W*)*", re.I)
    for gate, verbs in (("remember", "(?:save|remember|store|keep) (?:it|that|this)"), ("forget", "(?:delete|remove|erase) (?:it|that|this|them|all)"))
}  # fmt: skip
NO = re.compile(
    r"\W*(?:no|nope|nah|never ?mind|cancel|stop|don['’]?t|do not|leave it|keep it|better not|forget it)\b(?:\W*(?:no|thanks|thank you|please|don['’]?t|do not|do (?:it|that)"
    r"|leave it|keep it|never ?mind))*\W*",
    re.I,
)
_LIKED = re.compile(
    r"\b(?:good|great|excellent|nice|perfect|brilliant|right|correct|exactly|helpful|useful|impressive|spot on|well done|clear|love|best|matches)\b",
    re.I,
)
_DISLIKED = re.compile(r"\b(?:not|never|no|nope|but|wrong|only|half|less|nah|un\w+|more|too|year|date)\b|n['’]t\b", re.I)
_BYE = re.compile(r"\b(?:bye|goodbye|see you|good night|later)\b", re.I)
_THANKS = re.compile(r"\b(?:thanks?|thank you|thx|cheers|great|perfect|nice|awesome|cool|helpful)\b", re.I)


@dataclass(frozen=True)
class AppFacts:
    """What is true of this installation and this reader right now."""

    documents: int  # visible to the reader
    passages: int
    provider: str  # "offline" or the cloud provider that receives passages
    conversation_days: int
    max_upload_mb: int


def reply(question: str, text: str) -> Answer:
    return Answer(question=question, text=text, generator=GENERATOR)


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _bullets(lines: Sequence[str]) -> str:
    return "\n".join(f"- {line}" for line in lines)


# ---------- small talk and help ----------
def small_talk(message: str, app: AppFacts) -> str:
    if _BYE.search(message):
        return "Goodbye."
    if _THANKS.search(message):
        return "You are welcome. Ask another question whenever you like."
    return f"Hello. I answer questions from your documents and show the sources. {_holdings(app)}"


def _holdings(app: AppFacts) -> str:
    if not app.documents:
        return "There are no documents that you can read yet: add some on the Documents page."
    return f"You can ask about {_count(app.documents, 'document')} ({_count(app.passages, 'passage')})."


def _files(app: AppFacts) -> str:
    kinds = [e.upper() for e, (kind, _) in TYPES.items() if kind not in ("code", "image") and e not in ("htm", "markdown")]
    return (
        f"Add files on the Documents page: {', '.join(kinds)}, source code, and images with text (PNG, JPEG, TIFF, WEBP), "
        f"up to {app.max_upload_mb} MB each. A changed file with the same name replaces the old version."
    )


def _deleting(app: AppFacts) -> str:
    kept = (
        f"Conversations are deleted by themselves {_count(app.conversation_days, 'day')} after the last message."
        if app.conversation_days
        else "Conversations stay until you delete them."
    )
    return (
        "To delete a document, open the Documents page and choose Delete; its text, facts and the stored answers that rest on it go too. "
        "You can delete one conversation or all of them, and single facts that you asked me to remember. "
        f"{kept}"
    )


def _privacy(app: AppFacts) -> str:
    if app.provider == "offline":
        return "No language model provider is set up. Your documents, questions and conversations are stored on this computer."
    return (
        f"Documents and conversations are stored on this computer, but questions and the passages needed to answer them are sent to {app.provider}, "
        "the language model provider that is set up."
    )


_HELP = (
    (re.compile(r"\b(?:delet\w*|remov\w*|eras\w*|clear|forget)\b", re.I), _deleting),
    (re.compile(r"\b(?:upload\w*|add|import|supported|formats?|file types?|types? of files?|pdfs?|word|excel|powerpoint|csv|images?|kinds? of (?:files?|documents?))\b", re.I), _files),
    (re.compile(r"\b(?:privat\w*|privacy|cloud|stored?|send|sent|secure|security|safe|offline|local(?:ly)?|internet|data|model)\b", re.I), _privacy),
    (re.compile(r"\bhow many\b|\bwhich (?:documents|files)\b", re.I), _holdings),
)  # fmt: skip


def app_help(message: str, app: AppFacts) -> str:
    parts = [text(app) for pattern, text in _HELP if pattern.search(message)]
    if parts:
        return "\n\n".join(parts[:2])
    return "\n\n".join([
        "I answer questions from your documents and cite the passage behind every statement. I do not use other knowledge, and I say "
        "so when the documents do not hold an answer.",
        "You can ask:\n" + _bullets([
            "about one thing: who leads it, where it is, when it began",
            "how two things are connected, or how they compare",
            "for a list or a count of what the documents mention",
            "for the main themes of the whole collection",
            "a follow-up in the same conversation, such as “and where is it based?”",
        ]),
        "In a conversation, “remember that ...” keeps a fact about you, “what do you remember?” shows them, and “forget ...” deletes one.",
        _holdings(app),
    ])  # fmt: skip


# ---------- facts ----------
def fact_in(message: str) -> str:
    """The user's words without the request to remember them; "" when nothing is left."""
    text = _REMEMBER.sub("", message, count=1)
    if text == message:
        text = _REMEMBER_LAST.sub("", message, count=1)
    text = _PLEASE.sub("", _FOR_LATER.sub("", text)).strip(" ,;:-–")
    return text if re.search(r"\w", text) else ""


def shall_i_remember(message: str) -> str:
    fact = fact_in(message)
    return f"Should I remember this: “{fact}”? Say “yes” to save it." if fact else NOTHING_TO_REMEMBER


def remembered(fact: UserFact) -> str:
    return f"I will remember what you told me: “{fact.text}”. It helps me to understand your questions and is never used as a source."


NOTHING_TO_REMEMBER = "What should I remember? For example: “remember that my team works on ...”."
ONLY_IN_CONVERSATION = "I keep and delete facts only inside a conversation. Start one and say it again."


def recalled(facts: Sequence[UserFact], turns: Sequence[Turn]) -> str:
    parts = []
    if facts:
        parts.append("You told me:\n" + _bullets([f.text for f in facts]))
    asked = [t.question for t in turns if t.intent.gate == "question"][-MAX_QUESTIONS:]
    if asked:
        parts.append("You recently asked in this conversation:\n" + _bullets(asked))
    return "\n\n".join(parts) or "You have not asked me to remember anything, and there are no earlier questions here."


@dataclass(frozen=True)
class Forget:
    delete: list[UserFact]
    text: str


def forget(message: str, facts: Sequence[UserFact]) -> Forget:
    """Delete only what the message clearly means; otherwise ask."""
    if _WHOLE_CHAT.search(message):
        return Forget(
            [], "I did not delete anything. Use Delete next to a conversation, or delete all of them at once; both are final."
        )
    if not facts:
        return Forget([], "There is nothing to forget: you have not asked me to remember anything.")
    meant = _FORGET.sub("", message, count=1).strip()
    left = "It can still be read in earlier messages of a conversation until you delete that conversation."
    if _EVERYTHING.match(meant):
        return Forget(list(facts), f"I deleted everything you had asked me to remember ({_count(len(facts), 'fact')}). {left}")
    wanted = terms(meant)
    found = [f for f in facts if squash(f.text) == squash(meant)]
    found = found or [f for f in facts if wanted and wanted <= terms(f.text)]
    if len({squash(f.text) for f in found}) == 1:
        return Forget(found, f"I no longer remember: “{found[0].text}”. {left}")
    lead = "More than one fact fits." if found else "I am not sure which fact you mean."
    listed = _bullets([f.text for f in found or facts])
    return Forget([], f"{lead} Say “forget” with the words of the one to delete:\n{listed}")


def likely_meant(message: str, facts: Sequence[UserFact]) -> list[UserFact]:
    """The one fact that shares most words with a loosely worded request, all of them when it says so, or none."""
    wanted = terms(_NOT_ABOUT_A_FACT.sub(" ", message))
    shared = {f.id: len(wanted & terms(f.text)) for f in facts}
    best = [f for f in facts if shared[f.id] and shared[f.id] == max(shared.values())]
    if best:
        return best if len({squash(f.text) for f in best}) == 1 else []
    return list(facts) if _ALL_FACTS.search(message) else []


def agrees(message: str, gate: str) -> bool:
    """A plain yes to "Should I remember/forget this?", and nothing else."""
    return _AGREES[gate].fullmatch(message) is not None


def shall_i_forget(message: str, facts: Sequence[UserFact]) -> str:
    """Asks first and names every fact that a “yes” deletes."""
    meant = likely_meant(message, facts)
    if _WHOLE_CHAT.search(message) or not facts:
        return forget(message, facts).text
    if not meant:
        return f"I am not sure which fact you mean. Say “forget” with the words of the one to delete:\n{_bullets([f.text for f in facts])}"
    if len(meant) == 1:
        return f"Should I forget this: “{meant[0].text}”? Say “yes” to delete it."
    return f"Should I delete everything you asked me to remember? Say “yes” to delete these {_count(len(meant), 'fact')}:\n{_bullets([f'“{f.text}”' for f in meant])}"


def confirmed(message: str, asked: str, facts: Sequence[UserFact]) -> Forget:
    """After a “yes”: only what the question back showed, and only if it still is what the message means."""
    shown = [f for f in likely_meant(message, facts) if f"“{f.text}”" in asked]
    if not shown:
        return Forget([], "I did not delete anything: that fact is not stored any more.")
    return Forget(shown, f"I deleted {_count(len(shown), 'fact')}:\n{_bullets([f.text for f in shown])}")


NOTHING_CHANGED = "All right, I changed nothing."


# ---------- feedback and questions back ----------
def feedback(message: str, last: Turn | None) -> str:
    """`last`: the latest turn that answered a question."""
    if _LIKED.search(message) and not _DISLIKED.search(message):
        return "Good to know. Ask another question whenever you like."
    ways = "To get a better answer, name the person, organisation or thing in full, ask for one thing at a time, or choose another search method."
    if last is None:
        return f"I answer only from your documents. {ways}"
    if last.answer is None:
        return f"The last answer can no longer be shown, because a document behind it was deleted or is out of your reach. {ways}"
    if not last.answer.citations:
        return f"I found nothing in your documents that I could cite for the last question. {ways}"
    sources = dict.fromkeys(f"{c.document_title}{f', page {c.page}' if c.page else ''}" for c in last.answer.citations)
    return f"The last answer rests on these sources. Open them to check it:\n{_bullets(list(sources))}\n\n{ways}"
