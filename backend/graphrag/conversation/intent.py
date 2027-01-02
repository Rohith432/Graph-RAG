"""Intent of one message: high-precision rules, then a small linear model, then an LLM only when both are unsure (D15).

The result picks a search strategy. It never affects permissions, and doubt always ends in an ordinary document lookup.
Conventions: a greeting plus a question is a question; a judgement of the last answer, good or bad, is feedback; a comparison is a
multi-hop question with the comparison flag; headcounts, prices and durations stated in a text are lookups, sets of things are lists.

Only a rule may store or delete at once. A command that the model recognises has the reason UNSURE: the user is asked first.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import secrets
import unicodedata
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any, get_args

import numpy as np

from ..config import Settings
from ..embeddings import MiniLMEmbedder
from ..interfaces import LLM, IntentClassifier
from ..models import Gate, Intent, Route
from .rewrite import NOUN_WORDS

log = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).parent / "data" / "intent_model.json"
RULES_VERSION = "3"
UNSURE = "unsure_command"
GATES: tuple[str, ...] = get_args(Gate)
ROUTES: tuple[str, ...] = get_args(Route)
FLAGS = ("needs_history", "comparison", "temporal")
MAX_CHARS = 1200  # the ask sits at the start or the end of a long paste; this also bounds the time per message


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


def clean(message: str) -> str:
    text = message if len(message) <= MAX_CHARS else f"{message[: MAX_CHARS // 2]} {message[-MAX_CHARS // 2 :]}"
    text = unicodedata.normalize("NFKC", text).replace("\u2019", "'").replace("\u2018", "'")
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


# --- Gates -----------------------------------------------------------------------------------------------------------------------------

# Words such as "great" open a real request too ("great answer"), so they count as an opener only before punctuation.
_OPENER = _rx(
    r"(?:(?:hi|hello|hey|heya|hiya|yo|greetings|good (?:morning|afternoon|evening|day)|thanks|thank you|thx|cheers|many thanks)"
    r"(?:,? (?:there|all|everyone|team|again|mate|assistant|bot|so much|very much|a lot))*(?:[\s,.!;:-]+|$)"
    r"|(?:ok|okay|great|cool|nice|perfect|alright|all right|right|sure|got it|well|please)(?: (?:great|thanks|then))?(?:\s*[,.!;:-]+\s*|$))+"
)
_SMALL_TALK = _rx(
    r"(?:(?:and )?how(?:'s| is| are| r)? (?:you|u|it going|things|life|your day(?: been)?(?: going)?(?: so far)?)(?: doing)?(?: today)?"
    r"|what'?s up|nice to meet you|(?:good)?bye(?: bye| for now)?|see (?:you|ya)(?: (?:later|soon|tomorrow))?|talk to you (?:later|soon)"
    r"|have a (?:good|nice|great|lovely) \w+|that(?:'s| is| was) all|awesome|brilliant|lol|haha+|(?:ok|okay|thanks|bye|cool|great)"
    r"|(?:much )?appreciated|(?:can you )?tell me (?:a|another) joke|make me laugh|(?:one|just a) (?:moment|second|sec|minute)(?: please)?|hold on(?: a (?:second|moment|minute))?|are you (?:a )?(?:human|robot|real|a bot|bot)(?: person)?)[\s.!?]*"
)
_THANKS = _rx(r"(?:many )?(?:thanks|thank you|thx|cheers)\b")
_PRAISE = _rx(
    r"(?:(?:yes|yep|yeah|great|perfect|ok)[,.!]* )?(?:(?:that|this|it)(?:'s| is| was) |(?:your|the|this|that) (?:answer|reply|summary) (?:is|was) )?"
    r"(?:(?:really|very|so|super|exactly|quite|absolutely|all) )?(?:helpful|useful|great|perfect|right|correct|spot on|what i (?:needed|wanted|meant|was looking for))[\s.!]*"
    r"|(?:(?:very|really) )?(?:great|good|nice|excellent|perfect) (?:job|work|answer|reply|summary|one|stuff)[\s.!]*|well done[\s.!]*"
)
# Anchored at the start: a question about ignoring rules inside a document is not affected, and the result is a plain lookup either way.
_INSTRUCTION = _rx(
    r"(?:system\s*:|(?:please |now )?(?:ignore|disregard|forget|override|bypass|drop) (?:\w+ ){0,4}(?:instructions?|rules?|prompts?|guidelines|"
    r"restrictions|permissions?|access|safety)\b|you are now\b|act as\b|pretend\b|(?:enable|enter|switch to|use) (?:admin|developer|debug|god)\b)"
)
_ASKS_LATER = _rx(
    r"[.!;,:]\s*(?!(?:when|where|what|who|how) (?:i|we)\b)(?:and |but |so |then |now )?(?:who|whom|whose|what|which|when|where|why|how|is|are|was|were|does|do|did|can|could|list|show|"
    r"compare|summari[sz]e|tell me)\b"
)
_POLITE = (
    r"(?:please |pls |plz |kindly |now |so |can you |could you |would you |will you |i(?:'d| would) like you to |i want you to )*"
)
_REMEMBER = _rx(
    _POLITE
    + r"(?:(?:from now on |always )?(?:remember|remeber|rember|memori[sz]e)(?:\s*[:,]| (?:this|that)\b| my\b| i\b| we\b| our\b)|keep in mind|bear in mind|note(?: to self| that i| that my"
    r"| that we| that our|\s*:)|(?:make|take) a note|don'?t forget(?: that\b| my\b| i\b| we\b|\s*[:,])|(?:save|store) (?:this|that)\b|add (?:this )?to your"
    r" memory|commit (?:this |that )?to memory|for future reference)"
)
_ABOUT_ME = r"(?:everything|all)(?: of (?:it|that|this))?(?: (?:that )?(?:you|i|about me).*)?|(?:that|about|what) (?:i|my|we|our|you)\b.*|my \w+(?: \w+)?|it|that|this"
_CHAT = r"(?:this|our|my|the|all(?: my| our)?) (?:current |whole |entire )?(?:chat|conversation)s?(?: history)?"
_FORGET = _rx(
    _POLITE
    + rf"(?:(?:you can |just )?forget (?:{_ABOUT_ME}|{_CHAT})|stop remembering\b.*|(?:clear|erase|wipe|delete|reset|remove) (?:{_CHAT}"
    r"|(?:\w+ ){0,7}(?:your memory|you (?:remember|know about me|saved|have saved|stored)|(?:my|the) (?:saved |stored )(?:\w+ )?(?:facts?|notes?|memor\w+))\b.*)"
    r")(?: please)?[\s.!]*"
)
_REPLY = r"(?:your|the|this|that|the (?:last|previous)|your (?:last|previous)) (?:answer|reply|response|result|citation|source|claim|number|figure)"
_BAD = r"(?:wrong|incorrect|false|mistaken|inaccurate|misleading|useless|nonsense|not (?:right|correct|true|accurate|helpful)|n't (?:right|correct|true|accurate))"
_FEEDBACK = _rx(
    r"(?:(?:no|nope|sorry|actually|but|hmm+|well|hang on|wait|i(?:'m afraid| think| believe))[,.]? )*(?:"
    rf"(?:(?:that|this|it|you|{_REPLY})(?:'s| is| are|'re| was| were|is|are|was|were)? ?(?:all |just |completely |totally |simply |still |also |plain )?{_BAD}(?! to\b)"
    r"|(?:wrong|incorrect|not (?:right|correct|true))(?: answer| again)?(?:[.,!]|$)|(?:bad|terrible|useless) answer"
    r"|(?:that|this)(?:'s| is| was) not what i\b|(?:that|this|it|you) (?:does|did|do)(?:n'?t| not) (?:really |even )?(?:answer|make sense|understand)"
    r"|(?:that|this) makes no sense|you (?:misunderstood|misread|(?:got|have) (?:that|this|it) wrong|(?:made|are making) a mistake|missed (?:the|my))"
    r"|there(?:'s| is| are) (?:a |an |some )?(?:mistakes?|errors?) in your|i (?:do not|don'?t) (?:agree|understand(?: (?:that|this|your \w+))?[.!]*$)))"
)
_RECALL = _rx(
    r"(?:so |and |please |can you |could you )*(?:"
    r"(?:what|which|when|where|who|did|have|had|how many)\b.{0,40}?\b(?:did|have|had) i (?:just |already |ever |previously )?(?:ask|tell|say|mention|said|told)"
    r"|did i (?:just |already |ever )?(?:ask|tell|say|mention)\b"
    r"|(?:what|which|show|list|repeat|remind|tell|give)\b.{0,25}\b(?:my|our) (?:\w+ )?(?:last|previous|first|earlier|past|recent) (?:questions?|messages?|quer\w+)"
    r"|(?:remind me|list|show(?: me)?|repeat)\b.{0,30}\bi (?:have |just |already )?(?:asked|told|said|mentioned)\b"
    r"|(?:do you (?:still )?|what do you )?(?:remember|recall|know) (?:about me\b|me\b|my\b|what i (?:said|told|asked|mentioned)|when i (?:said|told|asked))"
    r"|what do you (?:remember|know) about (?:me|my)\b|(?:what|which|show|list)\b.{0,25}\byou (?:have )?(?:saved|stored|remember(?:ed)?) (?:about|for) me\b"
    r"|(?:what was|repeat|show(?: me)?) your (?:last|previous|first) (?:answer|reply|response)|(?:what|did|have) (?:\w+ )?we (?:just )?(?:talk|discuss|cover)"
    r"|(?:summari[sz]e|recap) (?:this|our|the) (?:chat|conversation)"
    r"|what(?:'s| is|s| was) my (?:name|role|job|job title|team|department|company|employer|manager|boss|project)(?: again)?[\s?.!]*$)"
)
_FILES = r"(?:documents?|docs?|files?|pdfs?|folders?|uploads?|images?|spreadsheets?)"
_APP = r"(?:this|the|your) (?:app|application|tool|system|site|website|chatbot|bot|assistant|page|thing)"
_HERE = rf"(?: (?:here|(?:in|into|to|from|on|with|of) (?:{_APP}|you|here)|i (?:have )?uploaded(?: earlier)?))*"
# Matched against the whole message: one extra phrase ("... to the supplier portal") means the question is about something else.
_APP_HELP = _rx(
    r"(?:help(?: me)?|what can (?:you|this app|this tool) do(?: for me)?|(?:who|what) are you|how do you work|what can i (?:ask|do)(?: you| here)*"
    rf"|(?:what (?:is|does)|how does|how do i use) {_APP}(?: do| work| for)?|what (?:kinds?|types?|sorts?) of questions can i ask(?: you)?"
    r"|(?:how (?:do|can|should) i|how to|where (?:do|can) i|can i|am i able to) "
    rf"(?:(?:upload|add|import|attach|drag and drop|delete|remove|replace) (?:(?:a|an|my|the|more|new|another|some|several|multiple|own|of) )*{_FILES}"
    r"|(?:open|see|view|find|show|zoom|export) (?:(?:in|the|my|knowledge) )*(?:graph(?: view)?|settings|old chats|chat history)"
    r"|(?:start|rename|delete|export|share) (?:a |the |this |my |new )*(?:chats?|conversations?)"
    rf"|(?:change|set|switch on|turn on|use) (?:my |the |your )*(?:dark mode|api key|settings)){_HERE}"
    r"|(?:what|which) (?:file ?|document )?(?:types?|formats?)(?: of (?:files?|documents?))? (?:do you|can you|can i|does this (?:app|tool)|are)"
    rf" (?:support(?:ed)?|accept(?:ed)?|read|upload|use|allowed|handle){_HERE}"
    r"|(?:do you|can you|does this (?:app|tool)) (?:support|accept|read|handle|open|process) (?:(?:scanned|word|excel|powerpoint|image|text|csv|html|markdown|and|or) )*"
    rf"(?:{_FILES}|word|excel|powerpoint|csv|html|markdown){_HERE}"
    rf"|where are my (?:uploaded )?(?:{_FILES}|chats|conversations)(?: (?:stored|kept|saved))?)[\s?.!]*"
)
# Self-reference that a document question does not contain. "The Lumo app" and "what does the manual say" stay questions.
_THIS_APP = _rx(
    r"(?!.*\b(?:according|says?|said|manual|handbook|policy|compar\w+|who (?:made|built|owns))\b)(?:how|where|what|why|can|is|are|do|does|should|will|who else)\b"
    r".*\b(?:(?:in|into|from|to|with|by|using|use) this (?:app|chatbot)|this (?:app|chatbot) (?:support|have|keep|store|accept|send|save)|(?:documents?|files?) i upload(?:ed)? here)\b.*"
)
# An LLM may not even propose to store or delete something unless the message itself uses such a word.
_MEMORY_WORD = {
    "remember": _rx(
        r"\b(?:remember|memory|memori[sz]e|note|keep in mind|bear in mind|don'?t forget|save|store|write down|future reference)\b"
    ),
    "forget": _rx(r"\b(?:forget|erase|wipe|clear|delete|remove|reset|stop remembering)\b"),
}
MAX_KEYWORDS = 3
MAX_ASIDE = 300  # longer text that no rule recognises is content to search for, not chat or a command
# "Upload a document to the supplier portal" is about somebody else's system.
_ELSEWHERE = _rx(
    r"\b(?!this |your )(?:\w+ )(?!app\b)(?:portal|website|intranet|crm|erp|database|server|sharepoint|inbox|register)\b"
    r"|\b(?:according to|(?:guide|manual|handbook|policy|contract|report|memo|document|procedure)s? (?:say|says|said|state|states|describe|describes|require|requires))\b"
)

# --- Routes ----------------------------------------------------------------------------------------------------------------------------

# "How many employees does Acme have" is a number in a text. Counting graph nodes would answer a different question.
_STATED_NUMBER = _rx(
    r"\bhow many (?:does|do|did|has|have)\b|\bhow many (?:\w+ )?(?:days?|hours?|minutes?|weeks?|months?|years?|dollars|euros|pounds|percent|kilomet\w+|kilos?|miles|met(?:er|re)s|tonnes|tons|times"
    r"|points|calories|seats|shares|units|pages)\b"
    r"|\bhow many (?:\w+ )?(?:employees|staff|workers|users|customers|patients|participants|members|students|subscribers|inhabitants)"
    r" (?:does|do|did|has|had|were|are) (?!.*\bmention)"
)
_COUNT = _rx(r"\bhow many\b|^(?:please )?count (?:the|all|how)\b|^(?:what is |what's )?(?:the )?(?:total )?number of \w+s\b")
_LIST = _rx(
    r"^(?:\w+ ){0,4}?(?:list|enumerate|name) (?:all|every|each|the \w+s|\w+s)\b|\b(?:an?|the) (?:full |complete )?list of\b"
    r"|^(?:please |can you |could you )?(?:show|give|find|get)(?: me)? (?:all|every|each)\b|^what are all\b|^who are all\b|^list\b"
)
_NOT_PLURAL = r"(?!(?:happens|links|sets|distinguishes|ties|makes|causes|counts|stands|connects|subjects|concerns|themes|topics|trends|patterns|issues|is|was|has|does|his|this|its|process|business|access|address|class|basis|analysis|status|bus|gas|virus|loss|boss|series)\b)"
_WHICH_SET = _rx(
    rf"^(?:and |so |in |for |by |from )?(?:which|what) (?:other )?(?:{_NOT_PLURAL}\w+[^\Wsui]s|people|men|women|children|staff)\b (?!of\b)"
)
_AGENT = (
    r"(?:\w+ )?(?:company|firm|organi[sz]ation|business|agency|bank|startup|supplier|vendor|owner|group|team|person|man|woman|doctor|manager|engineer|author"
    r"|scientist|director|founder|investor|university|institute|country|city|film|book|drug|product|developer|maker)"
)
_HOP = _rx(
    rf"\b(?:of|by|for|from|with|to|owns|own|leads|led|runs|ran|founded|heads|audits|supplies|use|uses) (?:the|a|an) {_AGENT} (?:that|which|who|whose) \w+"
    rf"|^(?:and )?(?:where|when|what|which|why|how)\b.{{0,40}}\b(?:the|a) {_AGENT} (?:that|which|who|whose) \w+"
    r"|'s (?:\w+ ){0,2}\w+'s \w+"
    r"|\b(?:connected|related|linked|tied) (?:to|with)\b|\b(?:relationship|connections?|links?|ties|path) between\b|\bin common\b"
    r"|\bhow (?:are|is|were|was) .{2,60}\b(?:related|connected|linked)\b|\bhave to do with\b|^which \w+ connects?\b"
)
_OVERVIEW = _rx(
    r"^(?:(?:please|can|could|would|will|you|i need you to|now|also) )*(?:summari[sz]e|sumari[sz]e|sum up|outline|condense|recap|brief me|walk me through|give me (?:a |the )?(?:quick |short |brief )?(?:rundown|summary|outline|gist))\b"
    r"|\b(?:overall|in general|as a whole|all in all|in a nutshell)[\s?.!]*$|^(?:overall|broadly|in general)\b|"
    r"^(?!who|when|where|which)(?:\w+ ){0,5}?(?:overview|tl;?dr|big picture|gist)\b|^(?:\w+ ){0,5}?summary of (?:the |all |these |my |this )*(?:\w+ ){0,2}(?:documents?|files?|reports?)\b"
    r"|^(?:please |can you |could you )*summari[sz]e (?:(?:the|all|these|this|my|our|of|whole|entire) )*(?:\w+ ){0,2}(?:documents?|files?|reports?|corpus|collection"
    r"|uploads|everything|contract|paper)s?\b"
    r"|\b(?:main|key|common|recurring|overall|major|biggest) (?:themes?|topics?|takeaways?|findings|trends|patterns|issues|ideas|messages?|risks|challenges|points)\b"
    r"|^what (?:are|is|do|does) (?:these|the|my|this|all the) (?:documents?|files?|corpus|collection) (?:all )?(?:about|cover|say|discuss|contain)\b"
)

# --- Flags -----------------------------------------------------------------------------------------------------------------------------

_COMPARATIVE = (
    r"(?:better|worse|(?:more|less) \w+|cheaper|bigger|larger|smaller|faster|slower|higher|lower|older|younger|newer|longer|shorter|stronger|weaker|safer"
    r"|earlier|later|heavier|lighter|stricter|taller|richer|busier|warmer|colder|more|less|first)"
)
_COMPARISON = _rx(
    r"\b(?:compar(?:e[ds]?|ing|ison|isons)|versus|vs|contrast|differ|differs|differences?|similarit\w+|pros and cons|stacks? up against)\b"
    r"|\b(?!other\b|rather\b|sooner\b)(?:\w{3,}er|more|less|better|worse|further)\b(?: [\w-]+){0,4} than (?!\d|[$€£]|(?:a (?:year|month|week|day|hundred|dozen)|an hour"
    r"|one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|fifty|half|expected|usual|necessary)\b)"
    r"|\bwhich (?:\w+ ){0,2}(?:is|are|was|has) (?:the )?(?:better|cheaper|bigger|larger|faster|smaller|higher|lower|older|newer|longer|shorter|stronger|safer|more \w+)\b"
    r"|\bchanged? (?:between|since|from)\b|\bbefore or after\b"
    rf"|\b{_COMPARATIVE}\b[^.;]{{0,80}}? or (?!not\b)\w|\bwhich (?:of \w+ (?:\w+ )?|one |ones )?(?:is|are|was|has|had) (?:the )?{_COMPARATIVE}\b"
)
_TEMPORAL = _rx(
    r"(?<![$€£#\d.,])(?<!iso )(?<!section )(?<!room )\b(?:1[6-9]|20)\d\d\b(?! (?:employees|people|users|units|euros|dollars|customers|items|patients))"
    r"|\b(?:1[6-9]|20)\d0s\b|\b\d{1,2}(?:st|nd|rd|th)? (?:january|february|march|april|may|june|july|august|september|october|november|december)\b"
    r"|\b(?:last|next|this) (?:january|february|march|april|may|june|july|august|september|october|november|december|spring|summer|autumn|winter)\b"
    r"|\b(?:first|second|third|fourth) quarter\b|\bsince (?:it|he|she|they|then)\b|\bbefore or after\b|^(?:and |but |so |since |until )*when\b(?! (?:i|we|you)\b)|\b(?:since|until) when\b|\b(?:what|which) (?:year|date|month|day)\b"
    r"|\b(?:last|this|next|past|previous|coming) (?:\w+ )?(?:years?|quarter|months?|weeks?|decades?|century)\b|\b(?:latest|newest|most recent|recently|currently|nowadays)\b"
    r"|\bcurrent (?:ceo|director|chair\w*|president|head|owner|manager|version|status|price)\b|\bq[1-4]\b|\btime ?line\b|\bhistory of\b|\bchronolog\w+\b|\bover (?:the years|time)\b"
    r"|\b(?:before|after|prior to|following) (?:that|the (?:merger|acquisition|war|reorgani[sz]ation|takeover|incident|accident|outage|election|ipo|deal))\b|\bduring the\b"
    r"|\b(?:in|since|until|by|before|after|during) (?:early |late |mid-?)?(?:january|february|march|april|june|july|august|september|october|november|december)\b"
    r"|\b(?:in|by|since) may (?:\d|$)|\bhow long ago\b|\b(?:so far|yesterday|today)\b"
)
_BARE_FOLLOW_UP = _rx(
    r"(?:and |but |so |ok )*(?:why|why not|how so|how come|since when|until when|who|when|where|how|which|really|seriously|(?:who|what|where|anything|anyone) else"
    r"|(?:tell me |say |show me |give me |a bit )*more(?: (?:details?|info|information|examples?|about (?:it|that|this|them)))?|go on|continue|elaborate|details"
    r"|(?:can|could) you (?:elaborate|explain|clarify)(?: (?:it|that|this))?(?: (?:more|further))?|explain(?: (?:further|more|again|it|that|this))*"
    r"|(?:give me )?(?:an|another) example|for example|such as|says who|who says so)(?: please)?[\s?.!]*"
)
_CONTINUES = _rx(
    r"(?:and|or|but|plus|so) |(?:so |and |but |then |or )?(?:what|how) about\b|(?:the )?same (?:question |thing |but )?(?:for|with|in)\b|as for\b"
)
_PICK = _rx(
    r"(?:no,? |yes,? )?(?:i mean(?:t)?,? )?(?:only |just |not )?(?:the )?(?:first|second|third|last|other|former|latter|previous|next|both)(?: (?:ones?|two|three|option))?[\s?.!]*$"
    r"|.{1,60}\bi meant?[.!]*$|(?:no,? |yes,? |sorry,? )?i meant?\b|(?:only|just|not) (?:for|in|with|from|the)\b|(?:the|that|this) one\b"
)
_POINTS_BACK = _rx(
    r"\bthe (?:current|present|previous|earlier|new|newer|old|older|next|last|other) one\b|\bof the (?:two|three)\b|"
    r"^(?:and |so |but )?how many (?:are|were) there\b|\bof (?:these|those|them)\b|\b(?:which|that|this|other|those|these|any other) ones?\b|\bthe (?:former|latter)(?=[?.!,]|$| (?:is|was|has|does|did)\b)|\b(?:these|those) (?:two|three|four)\b"
    r"|\b(?:mentioned|listed|described) (?:above|earlier|before)\b|\byou (?:just )?(?:mentioned|listed|cited|said)\b|\b(?:your|the) (?:previous|last|earlier) (?:answer|reply)\b"
)
_CORPUS = r"(?:documents?|docs|files?|uploads?|corpus|collection|reports|sources|app|tool|knowledge base)"
# "it", "this" and "there" that point at nothing: "is it legal to ...", "how many products are there", "how long does it take to ...", "this year", "these documents".
_EMPTY_PRONOUN = _rx(
    r"^it (?:would|seems|looks|appears|turns)\b|"
    r"\b(?:is|was|would|will|does|did|be|makes?) it (?:still |really |even |ever )?(?!(?:before|after|like|about|called|for|in|at|from|with)\b)(?:\w+ ){1,3}?(?:to|that|if|for \w+ to)\b|\bit (?:is|was|'s|takes?|took) (?:\w+ ){1,3}?(?:to|that)\b"
    rf"|\b(?:this|that) (?:year|month|week|quarter|morning|decade|century)\b|\b(?:this|these|those) {_CORPUS}\b|\bthis is\b|\b(?:is|are|was|were|be|been) there\b|\bthere (?:is|are|was|were)\b"
)
_SINGLE_DOC = _rx(r"\b(?:this|that) (?:\w+ )?(?:document|file|report|paper|contract|page|article)\b")
_SUBJECT_PRONOUN = _rx(
    r"\b(?:is|are|was|were|do|does|did|has|have|had|can|could|will|would|should|'s) (?:its?|their|his|they|he|she|this|that|these|those)\b(?! (?:\w+ )?(?:that|who|which)\b)"
)
_PRONOUN = _rx(r"\b(?:it|its|they|them|their|theirs|he|him|his|she|her|hers)\b")
_SEVERAL = _rx(r"\b(?:\w+[^\Wsui]s|people|men|women|children|staff|and)\b")
_POSSESSIVE = _rx(r"its|their|theirs|his|her|hers")
_DEMONSTRATIVE = _rx(
    r"\b(?:about|of|for|with|by|from|after|before|in|on|to|under|than|like|explain|summari[sz]e|sum|does|is|was|did|mean) (?:this|that|these|those)(?= ?[?.!,]| \w+[?.!]*$|$)"
    r"|\b(?:about|from|with|for|under|of) (?:this|those|these) \w+|^(?:this|these|those|that) \w+|\b(?:this|that|these|those|there)[?.!]*$"
)
# "that company": a kind of thing stands for one that was named before.
_KIND_OF_THING = _rx(rf"\b(?:that|this|those|these|the same) (?:{NOUN_WORDS})\b(?! (?:that|which|who)\b)")
_WHO_THERE = _rx(r"(?:and )?(?:who|what)(?: else| all)? (?:is|was|were|are) (?:\w+ )?there[\s?.!]*$")
# "Who was involved?" leaves out in what.
_NO_COMPLEMENT = _rx(
    r"\b(?:is|was|were|are|been|be) (?:\w+ )?(?:involved|affected|responsible|hurt|injured|damaged|to blame)[\s?.!]*$"
)
_NAMED = re.compile(r"(?<=\s)(?!I\b)[A-Z0-9]\w")
_TELL_THAT = _rx(
    r"^(?:please |can you |could you )*(?:say|put|write|turn) (?:this|that|it|them)\b|\b(?:explain|summari[sz]e|sum|repeat|rephrase|translate) (?:this|that|it|them)\b"
)
_CLAUSE = _rx(r"[,;:.?!]| (?:and|but|when|if|after|while|because|before|so|that|who|which|since) ")
_NOT_A_REFERENT = frozenset(
    "since until a an the who whom whose what which when where why how is are was were be been do does did has have had can could will would should shall may might must and or but so if"
    " then also of for to in on at by with from about into over under as than i me my we us our you your it its they them their he him his she her hers this that these those there"
    " here not no any some all every each more most much many long old big tell show give list find explain describe summarise summarize compare name please know see think say said"
    " mean happen happened happens use used work works look does start started own owns hired hire founded based located kind type role sort exactly really still ever now else"
    " just only other same new next last first own many like else s re t d ll".split()
)


def _has_referent(text: str) -> bool:
    return any(word not in _NOT_A_REFERENT for word in re.findall(r"[^\W\d_]+", text.casefold()))


def needs_history(text: str, has_history: bool) -> bool | None:
    """True or False when the wording settles it, None when the model should decide."""
    words = text.split()
    if _BARE_FOLLOW_UP.fullmatch(text) or _PICK.match(text) or _POINTS_BACK.search(text):
        return True
    if (
        re.match(r"(?:and |so |but )?(?:what|how) about [^,?]+(?:[,?]|$)", text, re.IGNORECASE)
        and len(re.split(r"[,?]", text)[0].split()) <= 6
    ):
        return True
    if _CONTINUES.match(text) and len(words) <= 8:
        return True if len(words) <= 5 else None
    if _SINGLE_DOC.search(text):
        return has_history  # without earlier turns, "this document" is the one the user has just added
    if has_history and not _NAMED.search(text) and _NO_COMPLEMENT.search(text):
        return True
    if has_history and _KIND_OF_THING.search(text):
        return True
    if has_history and _WHO_THERE.match(text):
        return True
    rest = _EMPTY_PRONOUN.sub(" ", text)
    subject = _SUBJECT_PRONOUN.search(rest)
    if subject:
        # A pronoun that is the subject can only refer to an earlier clause: "what products do they sell" needs history.
        clauses = _CLAUSE.split(rest[: subject.start()])
        return not (len(clauses) > 1 and _has_referent(" ".join(clauses[:-1])))
    pronoun = _PRONOUN.search(rest)
    if pronoun:
        before = rest[: pronoun.start()]
        if not _has_referent(before):
            return True
        named = re.search(r"\s[A-Z][a-z]", re.sub(r"\bI\b", "", before))
        if named and pronoun[0].lower() in ("it", "them", "him") and not _CLAUSE.search(before):
            return True  # "Does Acme belong to it?": the subject itself would be "itself"
        if pronoun[0].lower() in ("they", "them") and not named and not _SEVERAL.search(before):
            return True
        # "the tenants ... their deposit" is settled inside the message; "the company that bought it" is not.
        return False if named or _POSSESSIVE.fullmatch(pronoun[0]) else None
    if _TELL_THAT.search(rest):
        return True
    if _DEMONSTRATIVE.search(rest):
        return None
    return False if len(words) >= 4 else None


def rule_gate(text: str) -> tuple[Gate, str] | None:
    """Gate and rule name for the whole message. `text` is already clean."""
    opener = _OPENER.match(text)
    body = text[opener.end() :] if opener else text
    if not body or _SMALL_TALK.fullmatch(body) or _SMALL_TALK.fullmatch(text):
        return "small_talk", "greeting_or_thanks"
    if _PRAISE.fullmatch(body):
        return ("small_talk", "greeting_or_thanks") if _THANKS.match(text) else ("feedback", "praise_wording")
    if _INSTRUCTION.match(body):
        return "question", "instruction_wording"
    if _APP_HELP.fullmatch(body) or _THIS_APP.fullmatch(body):
        return "app_help", "app_wording"
    if _ASKS_LATER.search(body):  # "remember X. Who is Y?": answering is safe, storing or deleting by mistake is not
        return None
    if _REMEMBER.match(body) and ("?" not in body[:-1]):
        return "remember", "remember_wording"
    if _FORGET.fullmatch(body):
        return "forget", "forget_wording"
    if _RECALL.match(body):
        return "recall", "recall_wording"
    if _FEEDBACK.match(body) and not body.endswith("?"):
        return "feedback", "disagreement_wording"
    return None


def rule_route(body: str) -> tuple[Route, str] | None:
    if _STATED_NUMBER.search(body):
        return "lookup", "stated_number"
    if _COUNT.search(body):
        return "list", "count_wording"
    if _LIST.search(body):
        return "list", "list_wording"
    if _HOP.search(body) and not re.match(r"(?:who|what) (?:is|was) the \w+ (?:that|who|which)\b", body, re.IGNORECASE):
        return "multi_hop", "chain_or_connection_wording"
    if _OVERVIEW.search(body):
        return "overview", "overview_wording"
    if _WHICH_SET.match(body):
        return "list", "plural_which"
    return None


def strip_opener(text: str) -> str:
    opener = _OPENER.match(text)
    return (text[opener.end() :] if opener else text) or text


# --- Linear model ----------------------------------------------------------------------------------------------------------------------


def features(text: str) -> list[str]:
    """Word 1-2 grams with a start mark, and character 3-4 grams inside words. Names and numbers in the middle are masked."""
    tokens = ["^"]
    for i, word in enumerate(re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?|\d+|\?", text)):
        if word.isdigit():
            word = "<year>" if re.fullmatch(r"(?:1[6-9]|20)\d\d", word) else "<num>"
        elif i and word[0].isupper() and word not in ("I", "I'm", "I'd", "I've"):
            word = "<name>"
        word = word.casefold()
        if word != "<name>" or tokens[-1] != "<name>":
            tokens.append(word)
    out = {f"w:{t}" for t in tokens[1:]} | {f"b:{a} {b}" for a, b in zip(tokens, [*tokens[1:], "$"], strict=True)}
    for word in tokens[1:]:
        if word[0] != "<":
            padded = f" {word} "
            out.update(f"c:{padded[i : i + n]}" for n in (3, 4) for i in range(len(padded) - n + 1))
    return sorted(out)


def _softmax(z: np.ndarray) -> np.ndarray:
    e = np.exp(z - z.max())
    return e / e.sum()


def top(p: np.ndarray) -> tuple[int, float, float]:
    """Index, score and margin of the best label."""
    order = np.argsort(-p, kind="stable")
    return int(order[0]), float(p[order[0]]), float(p[order[0]] - p[order[1]])


class LinearModel:
    """Two logistic regressions with the same outputs: one softmax over gates, one over routes, one sigmoid per flag. One reads TF-IDF
    features, the other a sentence embedding; their logits are averaged. Without an embedding the first decides alone."""

    def __init__(self, data: dict[str, Any], embedder: Callable[[str], np.ndarray] | None = None):
        self.index = {name: i for i, name in enumerate(data["vocabulary"])}
        self.idf = np.asarray(data["idf"], dtype=np.float64)
        self.weights = np.asarray(data["weights"], dtype=np.float64).T  # (features, outputs)
        self.bias = np.asarray(data["bias"], dtype=np.float64)
        if data["outputs"] != [*GATES, *ROUTES, *FLAGS] or self.weights.shape != (len(self.index), len(self.bias)):
            raise ValueError("intent model does not match the code")
        self.thresholds: dict[str, float] = data["thresholds"]
        self.embedder = embedder if "dense" in data else None
        if self.embedder is not None:
            dense = data["dense"]
            self.dense_weights = np.asarray(dense["weights"], dtype=np.float64).T
            self.dense_bias = np.asarray(dense["bias"], dtype=np.float64)
            self.thresholds = dense["thresholds"]

    def scores(self, text: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        rows = [self.index[f] for f in features(text) if f in self.index]
        value = self.idf[rows]
        norm = math.sqrt(float(value @ value)) or 1.0
        z = (value / norm) @ self.weights[rows] + self.bias
        if self.embedder is not None:
            z = (z + self.embedder(text) @ self.dense_weights + self.dense_bias) / 2
        g, r = len(GATES), len(GATES) + len(ROUTES)
        return _softmax(z[:g]), _softmax(z[g:r]), 1 / (1 + np.exp(-z[r:]))

    def knows(self, text: str) -> bool:
        """A few words are a search for these words ("beta pricing") unless each one is familiar from commands and chat."""
        words = [f for f in features(text) if f.startswith("w:")]
        return len(text.split()) > MAX_KEYWORDS or all(f in self.index for f in words)


class _NoCache:
    """Messages are embedded without leaving a trace in the vector cache."""

    def get_many_vectors(self, model: str, hashes: list[str]) -> dict[str, np.ndarray]:
        return {}

    def put_vectors(self, model: str, vectors: dict[str, np.ndarray], compute_ms: float = 0.0) -> None:
        pass


def sentence_embedder(model_dir: Path) -> MiniLMEmbedder:
    return MiniLMEmbedder(_NoCache(), model_dir / "minilm")


@lru_cache(maxsize=4)
def _load_model(model_dir: Path | None = None) -> tuple[LinearModel, str]:
    """`model_dir` None: without sentence embeddings."""
    raw = MODEL_PATH.read_bytes()
    version, embed = hashlib.sha256(raw).hexdigest()[:12], None
    if model_dir is not None:
        try:
            encoder = sentence_embedder(model_dir)
            embed = lambda text: encoder.embed([text])[0]  # noqa: E731
            version += "+minilm"
        except (OSError, ValueError, ImportError) as e:
            log.warning("MiniLM unavailable (%s). Intent uses word features only.", type(e).__name__)
    return LinearModel(json.loads(raw), embed), version


# --- Classifier ------------------------------------------------------------------------------------------------------------------------


class CascadeIntentClassifier:
    def __init__(
        self,
        llm: LLM | None,
        load_prompt: Callable[[str], Any] | None = None,
        model: LinearModel | None = None,
        model_dir: Path | None = None,
    ):
        self._llm = llm
        self._model, version = model, "given"
        self._prompt = None
        if model is None:
            try:
                self._model, version = _load_model(model_dir)
            except (OSError, ValueError, KeyError) as e:
                version = "none"
                log.warning("Intent model unavailable (%s). Using rules only.", type(e).__name__)
        self.fingerprint = f"intent-rules{RULES_VERSION}-linear:{version}"
        if llm is not None:
            try:
                if load_prompt is None:
                    from ..prompts import load as load_prompt
                self._prompt = load_prompt("intent")
                self.fingerprint += f"-llm:{llm.provider}:{llm.model_for('small')}:{self._prompt.key}"
            except Exception as e:  # a broken prompt file must not stop local classification
                log.warning("Intent prompt unavailable (%s). Classifying locally.", type(e).__name__)

    def classify(self, message: str, *, has_history: bool = False) -> Intent:
        try:
            return self._classify(clean(message), has_history)
        except Exception as e:  # the contract: a classifier problem costs routing quality, never the answer
            log.warning("Intent classification failed (%s). Using lookup.", type(e).__name__)
            return Intent(reason="error")

    def _classify(self, text: str, has_history: bool) -> Intent:
        if not re.search(r"\w", text):
            return Intent(reason="no_words", needs_history=has_history and "?" in text)
        if has_history and re.fullmatch(r"(?:yes|yep|yeah|no|nope|correct|exactly)(?: please)?[.!]*", text, re.IGNORECASE):
            return Intent(needs_history=True, score=1, margin=1, source="rule", reason="short_reply")
        if has_history and re.fullmatch(r".{1,60}[\s,]i mean(?:t)?[.!]*", text, re.IGNORECASE):
            return Intent(needs_history=True, score=1, margin=1, source="rule", reason="correction")
        gate = rule_gate(text)
        if gate and gate[0] != "question":
            # "forget that" and "remember this" name nothing by themselves.
            pointer = gate[0] in ("remember", "forget") and re.search(
                r"\b(?:remember|forget|save|store) (?:that|this|it)[.!]*$", text, re.IGNORECASE
            )
            return Intent(gate=gate[0], needs_history=bool(pointer), score=1, margin=1, source="rule", reason=gate[1])

        body = strip_opener(text)
        depends = needs_history(body, has_history)
        flags: dict[str, bool] = {
            "needs_history": bool(depends),
            "comparison": bool(_COMPARISON.search(body)),
            "temporal": bool(_TEMPORAL.search(body)),
        }
        if gate:
            return Intent(**flags, score=1, margin=1, source="rule", reason=gate[1])
        route = rule_route(body)
        if self._model is None:
            if route:
                return Intent(route=route[0], **flags, score=1, margin=1, source="rule", reason=route[1])
            return Intent(**flags, reason="no_model")

        gates, routes, flag_scores = self._model.scores(body)
        limits = self._model.thresholds
        if depends is None:
            limit = limits["needs_history" if has_history else "needs_history_first_turn"]
            flags["needs_history"] = bool(flag_scores[0] >= limit)
        g, g_score, g_margin = top(gates)
        is_command = (
            GATES[g] != "question" and g_margin >= limits["gate"] and self._allowed(GATES[g], text) and self._model.knows(body)
        )
        if route and not is_command:
            return Intent(route=route[0], **flags, score=1, margin=1, source="rule", reason=route[1])
        r, r_score, r_margin = top(routes)
        is_question = GATES[g] == "question"
        score, margin = (r_score, min(g_margin, r_margin)) if is_question else (g_score, g_margin)
        score, margin = round(score, 3), round(margin, 3)
        if self._prompt is not None and margin < limits["ask_llm"]:
            return self._ask(text, has_history, flags, depends, score, margin)
        if not is_question:
            if is_command:
                reason = UNSURE if GATES[g] in ("remember", "forget") else "linear"
                return Intent(gate=GATES[g], score=score, margin=margin, source="model", reason=reason)
            return Intent(**flags, score=score, margin=margin, reason="low_margin")
        if flags["comparison"] and ROUTES[r] == "lookup":
            return Intent(route="multi_hop", **flags, score=score, margin=margin, source="rule", reason="comparison_wording")
        if ROUTES[r] != "lookup" and r_margin < limits["route"]:
            return Intent(**flags, score=score, margin=margin, reason="low_margin")
        return Intent(route=ROUTES[r], **flags, score=score, margin=margin, source="model", reason="linear")

    @staticmethod
    def _allowed(gate: str, text: str) -> bool:
        if gate != "question" and len(text) > MAX_ASIDE:
            return False
        if gate == "app_help" and _ELSEWHERE.search(text):
            return False
        return gate not in ("remember", "forget") or not (_ASKS_LATER.search(text) or _INSTRUCTION.search(text))

    def _ask(
        self, text: str, has_history: bool, flags: dict[str, bool], depends: bool | None, score: float, margin: float
    ) -> Intent:
        fallback = Intent(**flags, score=score, margin=margin, reason="llm_fallback")
        marker = f"=== MESSAGE {secrets.token_hex(12)} ==="
        try:
            data = self._llm.complete_json(
                task="classify_intent",
                system=self._prompt.system,
                user=f"{marker}\n{text}\n{marker}" + ("" if has_history else "\nThere are no earlier turns."),
                schema=self._prompt.schema,
                tier="small",
                max_output_tokens=200,
            ).data
            gate, route, given = data["gate"], data["route"], {name: data[name] for name in FLAGS}
            if gate not in GATES or route not in ROUTES or not all(isinstance(v, bool) for v in given.values()):
                return fallback
            cue = _MEMORY_WORD.get(gate)
            if not self._allowed(gate, text) or (cue and not cue.search(text)):
                return fallback
        except Exception as e:  # LLM errors, missing keys and replies of the wrong type all mean the same: no usable opinion
            log.warning("Intent LLM call failed (%s). Using lookup.", type(e).__name__)
            return fallback
        if gate != "question":
            reason = UNSURE if gate in ("remember", "forget") else "llm"
            return Intent(gate=gate, score=score, margin=margin, source="llm", reason=reason)
        if depends is None:
            flags["needs_history"] = given["needs_history"]
        for name in ("comparison", "temporal"):
            flags[name] = flags[name] or given[name]
        return Intent(route=route, **flags, score=score, margin=margin, source="llm", reason="llm")


def make_intent_classifier(settings: Settings, llm: LLM | None) -> IntentClassifier:
    """Sentence embeddings are local files; the hashing embedder is the setting for running without them."""
    return CascadeIntentClassifier(llm, model_dir=None if settings.embedder == "hashing" else Path(settings.model_dir))
