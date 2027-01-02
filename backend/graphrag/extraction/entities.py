"""Entity extraction: offline rules over spaCy, or one schema-checked LLM call per chunk.

Offline, boundaries come mainly from capitalisation (the small NER model often merges or clips unfamiliar names) and
types from weighted votes: words inside the name, words around it, and the NER label. Votes are pooled over every
occurrence of a name in the chunk, so a name has exactly one type. Each name is reported once, at its first occurrence.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import nlp, ontology
from ..models import EntityExtraction, RawAlias, RawEntity
from ..prompts import load
from . import patterns, records
from . import title as titles

if TYPE_CHECKING:
    from spacy.tokens import Doc, Token

    from ..config import Settings
    from ..interfaces import LLM, Cache, EntityExtractor

PER, ORG, LOC, PROD = "PERSON", "ORGANIZATION", "LOCATION", "PRODUCT"
TECH, PROJ, EVENT, WORK, CONCEPT = "TECHNOLOGY", "PROJECT", "EVENT", "WORK", "CONCEPT"


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# ---------- general English vocabulary (no names from any corpus) ----------
# Last word of a name -> type ("... University"), or first word when followed by "of"/"for" ("Battle of ...").
_NAME_HEADS = {
    ORG: _words(
        "university college school institute institution academy agency authority ministry department bureau commission "
        "committee council board association alliance foundation federation union society league party parliament senate "
        "court bank group holdings inc inc. ltd ltd. llc llp plc corp corp. corporation company co co. gmbh ag sa partners "
        "industries insurance energy power marine aerospace retail logistics electronics semiconductors networks healthcare labs laboratory laboratories observatory hospital clinic museum library press media software "
        "technologies consulting solutions ventures capital airlines airways motors pharmaceuticals team division office "
        "center centre trust friends cooperative consortium organization organisation police army navy church guild"
    ),
    LOC: _words(
        "river lake sea ocean gulf bay mountains mountain island islands valley desert peninsula coast street avenue road "
        "boulevard square park forest canal bridge tunnel dam airport harbour harbor port province county district region "
        "empire kingdom republic territory village town city plaza building tower castle palace strait sound creek cove hill hills falls reef beach quay wharf dock docks pier moor marsh heath common junction terminal lighthouse marina hall arena stadium pavilion barracks racecourse estuary headland loch fjord canyon plateau highlands lowlands fen fens"
    ),
    EVENT: _words(
        "conference summit forum symposium workshop festival expo exhibition fair war battle siege revolution olympics games "
        "cup championship championships tournament hackathon election uprising rebellion massacre crisis congress convention "
        "webinar meetup marathon invasion crusade incident disaster regatta derby gala carnival jamboree biennale triennial parade"
    ),
    WORK: _words(
        "act treaty law bill directive regulation constitution charter declaration report handbook journal manifesto "
        "magazine gazette guide whitepaper accord accords ordinance agreement pact"
    ),
    PROD: _words(
        "platform app application suite cloud gateway dashboard portal console telescope collider engine studio system tool "
        "service assistant rover spacecraft satellite phone watch browser"
    ),
    TECH: _words("database protocol framework language sdk api algorithm compiler kernel runtime toolkit db"),
    PROJ: _words(
        "project programme program initiative scheme pilot demonstrator array trial extension"
    ),  # incl. named installations
    CONCEPT: _words("theory theorem principle effect hypothesis paradox model equation equations methodology"),
}
_HEAD_TYPE = {w: t for t, ws in _NAME_HEADS.items() for w in ws}
# Trades that end a company's or a group's name. Unlike "University of ...", no "of" follows them inside the name.
_TRADES = _words(
    "instruments foods batteries robotics systems brothers bakery farms theatre orchestra ensemble choir rovers wanderers athletic shipping "
    "ferries lines cruises freight haulage nursery growers orchards dairy estates infirmary surgery hospice playhouse opera ballet records studios "
    "builders cycles bikes boats cars tools supplies markets shipyard boatyard brewery distillery gallery archive archives textiles ceramics optics dynamics analytics biosciences sciences genomics "
    "books press pictures wines spirits cellars winery films games toys tiles glass steel castings mutual llp insurers stores foundry crew rangers engineering construction catering builders"
)
_HEAD_TYPE |= {w: ORG for w in _TRADES}
_SURNAMES = _words(
    "marsh moor heath hall mills banks hill hills woods brook forest park lake bay castle church guild wells rivers"
)
# Words that open an organization's name, often in other languages ("Hospital del Mar", "Studio Kamen").
_ORG_OPENERS = _words("hospital studio banco banca banque teatro galleria galeria accademia academia museo musée instituto institut istituto universidad "
                      "università universität université clínica fundación fondazione fondation grupo gruppo groupe atelier maison école escuela casa "
                      "cooperativa orchestre orquesta")  # fmt: skip
_FIRM_TAILS = _words("partners sons daughters co company associates brothers")
_LEGAL = _words("inc inc. ltd ltd. llc llp plc corp corp. corporation gmbh holdings")
_LOC_PREFIX = _words("lake mount mt mt. cape port fort isle")
# "X of Y" / "X for Y" is one name when X ends in one of these.
_OF_HEADS = (
    _NAME_HEADS[ORG]
    | _NAME_HEADS[EVENT]
    | _NAME_HEADS[WORK]
    | _words("gulf bay republic kingdom isle cape fall statue tower temple states house secretary duchy city theory law strait")
)

# A common noun beside a name ("the X database", "startup X", "X, a database", "X is a database") -> type.
_NOUNS = {
    ORG: _words(
        "company firm startup start-up retailer manufacturer vendor supplier bank agency nonprofit charity organization "
        "organisation corporation subsidiary publisher university college institute airline insurer consultancy employer "
        "provider group club band orchestra theatre practice school council studio gallery foundation trust association society charity carrier shipyard "
        "winery developer builder operator dairy choir federation outfit house insurer lender cooperative newspaper partnership surgery nursery "
        "provider automaker brewery competitor union hospital museum maker regulator ministry department"
    ),
    LOC: _words("city town village country region river lake island mountain state province county district capital suburb port"),
    EVENT: _words(
        "conference summit festival workshop symposium battle war tournament hackathon event expo ceremony storm hurricane typhoon cyclone"
    ),
    WORK: _words("book novel paper article essay poem play film movie song album report treaty thesis memoir textbook painting"),
    PROD: _words(
        "platform app application system tool portal product software suite device battery phone smartphone dashboard "
        "service website car vehicle telescope gadget console chatbot assistant scanner sensor appliance gateway browser "
        "controller robot crawler drone cell machine turbine camera printer chip processor reader handset headset "
        "sequencer viewer simulator ferry ship aircraft satellite truck train"
    ),
    TECH: _words(
        "protocol database framework library engine language cache api queue broker compiler algorithm technology toolkit "
        "sdk orchestrator datastore warehouse runtime standard cluster format server driver plugin middleware kernel"
    ),
    PROJ: _words("project initiative programme program"),
    PER: _words(
        "engineer scientist physicist chemist biologist author founder co-founder historian economist architect "
        "analyst lawyer professor mathematician developer novelist poet painter philosopher astronomer inventor journalist "
        "spokesperson politician researcher"
    ),
    CONCEPT: _words("theory theorem principle effect hypothesis concept methodology paradigm technique"),
}
_NOUN_TYPE = {w: t for t, ws in _NOUNS.items() for w in ws}
_DEVICES = _words(
    "sequencer viewer simulator controller robot crawler drone cell machine turbine camera printer chip processor reader handset headset sensor scanner"
)
_EVENT_NOUNS = _words("incident disaster scandal crisis affair massacre")  # "the X incident"
_UNIT_NOUNS = _words("team department division committee unit squad")  # "the X team": the noun belongs to the name
_CONCEPT_NOUNS = _words("effect theorem theory hypothesis paradox principle equation")

_TITLES = _words(
    "ceo cto cfo coo cio ciso cpo president vice vp chief officer executive operating director chairman chairwoman "
    "chairperson chair manager mayor governor minister prime chancellor senator judge justice professor prof prof. dr dr. "
    "mr mr. mrs mrs. ms ms. sir dame lord lady king queen prince princess emperor pope captain colonel general sergeant "
    "secretary ambassador commissioner founder co-founder engineer head lead senior deputy sen. rep. gen. lt. capt. st."
)
_PERSON_TITLES = _TITLES - _words("lead head general chief officer st. executive operating senior vice deputy prime")
_MONTHS_DAYS = _words(
    "january february march april may june july august september october november december monday tuesday wednesday "
    "thursday friday saturday sunday mondays fridays christmas easter spring summer autumn winter "
    "jan feb mar apr jun jul aug sep sept oct nov dec q1 q2 q3 q4 am pm bc ad bce utc gmt est pst"
)
_GENERIC = _words(
    "i the a an this that these those it he she they we you section chapter figure fig table appendix page note part step "
    "internet web government state company team board overview summary introduction conclusion background abstract contents "
    "references status owner date version name type description id total yes no active inactive pending done open closed "
    "completed planned true false none n/a tbd todo faq ui ux hr it kpi kpis sla url urls pdf usd eur gbp ceo cto cfo coo "
    "cio vp ok phase item customers users north south east west northern southern eastern western earth sun moon god bug "
    "api apis sdk ai us$ etc high low medium critical draft final delayed approved rejected"
)

_MONTHS = _words("january february march april may june july august september october november december")
_NUMBERED = _words("group team room gate day route highway level grade type table slide unit block building floor class stage zone "
                   "article act line track lane pier round week year world world-war volume issue question recommendation")  # fmt: skip
_SHOUTED = re.compile(r"\b[A-Z][A-Z'’]*\b(?:[ ,:&-]+(?:[A-Z][A-Z'’]*|\d+)\b){3,}")

_COMPASS = _words("north south east west northern southern eastern western")
# Titles that also begin place, institution and concept names ("King County", "General Relativity").
_TITLES_IN_NAMES = _words("general king queen prince princess lady lord president judge captain head lead st. senior")

# Widely used public technologies. Ambiguous ones are ordinary words or names and need a technical context.
_TECH_NAMES = _words(
    "postgresql postgres mysql mariadb sqlite mongodb redis memcached cassandra dynamodb elasticsearch opensearch neo4j "
    "clickhouse snowflake bigquery redshift kafka rabbitmq activemq kubernetes docker podman terraform ansible jenkins "
    "nginx haproxy prometheus grafana kibana logstash datadog splunk python javascript typescript kotlin scala haskell "
    "erlang elixir clojure perl php ruby c++ c# java golang fortran cobol matlab graphql grpc soap json yaml xml html css "
    "sql nosql http https http/2 http/3 tcp udp tcp/ip tls ssl ssh ftp smtp mqtt amqp websocket websockets oauth saml jwt "
    "openid ldap kerberos linux unix ubuntu debian android ios macos hadoop airflow databricks tensorflow pytorch "
    "keras scikit-learn pandas numpy django laravel react.js reactjs vue.js vue angularjs next.js node.js express.js "
    "jquery webpack graphrag llvm wasm webassembly cuda opengl vulkan bluetooth wi-fi wifi ethernet usb gps rfid blockchain "
    "bitcoin ethereum crispr pcr mri lidar lambda ec2 s3 rds eks ecs gcp aws azure .net asp.net git subversion maven gradle "
    "npm protobuf avro parquet iceberg hdfs cors dns vpn ipv4 ipv6 latex bert gpt-3 gpt-4 rabbitmq etcd zookeeper istio helm"
)
_TECH_AMBIGUOUS = _words(
    "go rust swift react angular flask spring spark storm flink hive consul vault dart julia r c ember oracle rest"
)
_VENDORS = _words("apache amazon aws google microsoft azure hashicorp ibm")

_NER = {
    "PERSON": (PER, 0.5), "ORG": (ORG, 0.45), "GPE": (LOC, 0.6), "LOC": (LOC, 0.55), "FAC": (LOC, 0.45),
    "PRODUCT": (PROD, 0.4), "EVENT": (EVENT, 0.6), "WORK_OF_ART": (WORK, 0.45), "LAW": (WORK, 0.6),
}  # fmt: skip

_EDITION = re.compile(r"(?:Mk|Mark|Version|Phase|Part|Chapter|Series|Type) (?:[IVX]+|\d+)$")
_ART = r"\s+(?:(?:the|an?|its|our|their|his|her|new|old|older|legacy|existing)\s+)*$"


def _cues(ending: str, rows: list[tuple[str, str, float]]) -> list[tuple[re.Pattern[str], str, float]]:
    return [(re.compile(p + ending if ending else r"^" + p, re.I), t, w) for p, t, w in rows]


_LEFT = _cues(_ART, [
    (r"\b(?:written|implemented|coded|programmed|rewritten) in", TECH, 0.7),
    (r"\b(?:wrote|rewrote|implement\w*|ported|porting)\b[^.;\n]{0,50}\b(?:in|from|to)", TECH, 0.5),
    (r"\b(?:depends?|relies|rely|runs?|running|built|hosted|deployed|maintain\w*)(?: \w+)? on(?: top of)?", TECH, 0.65),
    (r"\b(?:uses?|using|adopt\w*|built with|powered by|integrates? with|connects? to|via|speaks)", TECH, 0.45),
    (r"\bmigrat\w+\b[^.;\n]{0,50}\b(?:from|to)", TECH, 0.5),
    (r"\b(?:stor(?:es?|ed)|cach(?:es?|ed)|persist\w*|exports?)\b[^.;\n]{0,30}\b(?:in|to)", TECH, 0.45),
    (r"\b(?:sells?|sold|launch(?:ed|es)?|released?|releases|unveil(?:ed|s)|deployed|ships?|introduced|access(?:es)?)", PROD, 0.45),
    (r"\b(?:joined|joined from|works? for|worked for|employed by|acquired|acquired by|bought|bought by|competes? with"
     r"|partner(?:s|ed)? with|subsidiary of|owned by|rival)", ORG, 0.5),
    (r"\bat", ORG, 0.4),
    (r"\b(?:work(?:s|ed|ing)?|job|post|engineer|manager|director|head|researcher|nurse|teacher|professor|lecturer) at", ORG, 0.55),
    (r"[,.?!][\"”’] (?:said|says|asked|explained|added)", PER, 0.6),
    (r"\b(?:interest|stakes?|shares?|holding|shareholding|investment|investor) in", ORG, 0.6),
    (r"\b(?:joining|moving to|moved to|left|leaving) (?:work for )?", ORG, 0.3),
    (r"\b(?:director|secretary|board|members?) of", ORG, 0.4),
    (r"\b(?:work|patch|patches|plugin|support|documentation|licen[cs]e|manual|training|alternative|escalations?) (?:on|for|to)", PROD, 0.45),
    (r"\b(?:maintainer|developer|product owner|administrator)(?:,| for| of)", PROD, 0.55),
    (r"\b(?:reports? to|(?:led|managed|headed|directed|chaired|written|authored|invented) by|appointed|named|hired|replacing)", PER, 0.35),
    (r"\b(?:led|managed|headed|directed|chaired|run) by", PER, 0.55),
    (r"\b(?:ceo|chief executive|chief executive officer|founder|chairman|chairwoman|chair|president|subsidiary|employees|customers) of", ORG, 0.5),
    (r"\b(?:co-)?founded", ORG, 0.65),
    (r"\b(?:head|chief|boss|founder|leader|director|manager|president|ceo|cto|cfo|author|colleague|wife|husband|brother|sister|daughter|son)s?,?", PER, 0.6),
    (r"\b(?:based|headquartered|located|born|situated|offices?|held) in", LOC, 0.6),
    (r"\bborn (?:on )?[\w ,]{4,20} in", LOC, 0.7),
    (r"\bcapital of", LOC, 0.5),
    (r"\b(?:near|across|throughout)", LOC, 0.35),
    (r"(?:^|[a-z,] )in", LOC, 0.3),
    (r"\b(?:develops|maintains|manufactures|operates)", PROD, 0.5),
    (r"\b(?:attended|(?:spoke|presented|speaking|keynote)(?: [^.;\n]{1,30})? at)", EVENT, 0.35),
    (r"\b(?:wrote|published|authored|co-authored)", WORK, 0.65),
])  # fmt: skip
_RIGHT = _cues("", [
    (r"\s+(?:was born|wrote|resigned|joined|argued|studied|graduated|married|died|retired)\b", PER, 0.4),
    (r"\s+(?:explained|said|says|told|asked|noted|added|replied|recalled|wondered)\b", PER, 0.35),
    (r"\s+(?:acquired|bought|sells|appointed|employs|hired|announced|competes|partnered|merged)\b", ORG, 0.45),
    (r"['’]s (?:revenue|profits?|shares|ceo|cto|headquarters|board|staff|customers|employees|chief)\b", ORG, 0.45),
    (r"\s+(?:was|were|has been|have been|is being) (?:acquired|bought|founded|co-founded|taken over)\b", ORG, 0.65),
    (r"\s+(?:does not|did not|no longer|also|now|currently) (?:runs? on|depends? on|uses?|stores?|integrates?|supports?)\b", PROD, 0.4),
    (r"\s+(?:runs on|depends on|uses|stores|exports|is built|is written|integrates|supports)\b", PROD, 0.4),
    (r"\s+(?:version\s+)?v?\d+\.\d", PROD, 0.4),
    (r"\s+\((?:born|b\.)\s", PER, 0.6),
    (r"\s+(?:is|was)\b[^.;\n]{0,15}\bborn\b", PER, 0.6),
    (r",\s+who\b", PER, 0.5),
    (r",\s+\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b", LOC, 0.6),
    (r",\s+(?:aged\s+)?[1-9]\d,", PER, 0.7),
    (r",\s+(?:where|\d+ (?:miles|kilometres|km)\b)", LOC, 0.5),
    (r"\s+(?:co-)?founded\b", PER, 0.65),
    (r"(?:\s+(?:also|now|currently|still))*\s+(?:operates|employs|manufactures|designs|builds|develops|owns|funds|recruits|sponsors)\b", ORG, 0.55),
    (r",\s+which\s+(?:\w+\s+)?(?:operates|manufactures|designs|builds|makes|develops|owns|funds|sells|employs)\b", ORG, 0.5),
])  # fmt: skip

_HEADER_TYPES = {
    PER: "owner lead manager author ceo cto cfo contact director founder engineer speaker assignee reviewer chair president",
    ORG: "company organization organisation vendor client customer department team supplier partner employer organizer organiser "
    "agency publisher manufacturer sponsor subsidiary operator organizer organiser contractor club school hospital institution developer maker",
    LOC: "location city country headquarters hq site office region venue state birthplace",
    PROJ: "project programme program initiative",
    PROD: "product application app system platform tool service model equipment device software package module requires",
    TECH: "database framework language protocol technology technologies stack library datastore languages databases",
    EVENT: "event conference",
    WORK: "book paper publication",
}  # fmt: skip
_HEADER_TYPE = {w: t for t, ws in _HEADER_TYPES.items() for w in ws.split()}
_HEADER_CELL = re.compile(
    r"(?:^|(?<=[;|\n]))[ \t]*(?:[-*•]\s+)?(?:[\w-]+(?:\.[\w-]+)*\[\d+\]\.)?([A-Za-z][\w /-]{0,30}?)(?:\[\d+\])?[ \t]*:[ \t]+([^;|\n]+)",
    re.M,
)

_QUOTED = re.compile(r"[\"“]([^\"“”\n]{2,120})[\"”]")
_EMPHASISED = re.compile(r"(?<=[a-z,] )([*_])(?=[A-Z])(?P<title>[^*_\n]{2,80})\1(?![*\w])")  # "her book *The Long Winter*"
_TITLE_SMALL = _words("a an the of on in and or for to with from by at as is vs under over into about without through between")
_WORKS = _NOUNS[WORK]
_SPOKEN = _words("we i you are is was it's don't")
_WORK_BEFORE = re.compile(
    r"\b(?:book|novel|paper|article|essay|poem|play|film|song|album|report|titled|entitled|called|wrote|published)[\s,]*$", re.I
)

_ALIAS_TRIGGER = re.compile(
    r"(?P<mid>(?:\s+[a-z]+)?)\s*[,(]\s*(?:(?P<known>(?:(?:formerly|previously|also|originally)\s+(?:known\s+as|called|named))|a\.?k\.?a\.?)"
    r"|formerly|previously)\s+(?:the\s+)?[\"“']?"
)  # fmt: skip
# "X, the boat maker known until last year as Y"
_KNOWN_AS = re.compile(
    r", (?:an?|the) [^.,;\n]{2,40} (?:once |formerly |previously |also )?known (?:(?:until|before) [^.,;\n]{2,30} )?as (?:the )?"
)
_PAREN = re.compile(r"\s*\(\s*[\"“']?([^()\n\"”']{2,80})[\"”']?\s*\)")

_CAMEL = re.compile(r"^(?:[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+|[a-z]{1,2}[A-Z][A-Za-z0-9]{2,10}|[A-Z]{2,}[a-z][A-Za-z0-9]*)$")
_ACRONYM = re.compile(r"^[A-Z][A-Z0-9]{1,7}$")
_SURNAME_CAMEL = re.compile(r"^(?:Mc|Mac|De|Di|La|Le|Van|O)[A-Z][a-z]+$")
_VERSION = re.compile(r"^v?\d+(?:\.\d+)+$|^v\d+$")
_PARTICLES = _words("de van von der den du la le di da del bin ibn al el")
_LIST_SEP = re.compile(r"^\s*(?:[,/]\s+|,?\s*(?:and|or)\s+(?:the\s+)?)$")


@dataclass
class _Span:
    start: int  # character offsets
    end: int
    initial: bool = False  # capitalisation carries no information here (sentence, line or cell start)
    proper: bool = True  # tagged as a proper noun
    votes: dict[tuple[str, str], float] = field(default_factory=dict)  # (type, rule) -> weight

    def vote(self, type_: str, rule: str, weight: float) -> None:
        self.votes[type_, rule] = max(weight, self.votes.get((type_, rule), 0.0))

    def best(self) -> tuple[str, float]:
        """Strongest single non-NER vote."""
        return max(((t, w) for (t, r), w in self.votes.items() if r != "ner"), key=lambda x: x[1], default=("", 0.0))


def _is_cap(tok: Token) -> bool:
    return tok.text[0].isupper() or bool(_CAMEL.match(tok.text)) or tok.lower_ in _TECH_NAMES and not tok.is_lower


def _at_start(tok: Token) -> bool:
    if tok.is_sent_start or tok.i == 0:
        return True
    prev = tok.nbor(-1)
    return prev.is_space or prev.text in {":", "-", "•", "*", "“", '"', "|", ";"}


def _runs(doc: Doc, blocked: list[tuple[int, int]]) -> list[_Span]:
    """Maximal capitalised token runs, joined over 'of', '&', particles and tight hyphens where a name plausibly continues."""
    ent_of = {t.i: k for k, e in enumerate(doc.ents) for t in e}
    out: list[_Span] = []
    i, n = 0, len(doc)
    while i < n:
        tok = doc[i]
        if not _is_cap(tok) or tok.like_url or tok.like_email or any(s <= tok.idx < e for s, e in blocked):
            i += 1
            continue
        if tok.lower_ in _MONTHS and i + 1 < n and doc[i + 1].is_digit:  # "6 June 2024 Jane Porter, chief executive"
            i += 2
            continue
        if (
            tok.lower_ in _MONTHS and i and doc[i - 1].is_digit or _EDITION.match(doc[i : i + 2].text)
        ):  # "On 21 August Acme ...", "Mk II"
            i += 1 if tok.lower_ in _MONTHS else 2
            continue
        # All-caps words look the same everywhere, so a sentence-initial acronym is still evidence of a name.
        initial = _at_start(tok) and not _ACRONYM.match(tok.text)
        # A capitalised function word inside a sentence starts a title ("published On the ...").
        title = not initial and tok.lower_ in _TITLE_SMALL and doc[i - 1].lower_ in {"wrote", "published", "authored", "read"}
        title = title or i > 0 and doc[i - 1].lower_ in _WORKS  # "her paper Yield under Uncertain Inflow"
        # "known for The Long Winter": nothing but a title keeps its article capitalised
        title = title or not initial and tok.text == "The" and i + 1 < n and _is_cap(doc[i + 1]) and not doc[i - 1].is_title
        names_region = tok.lower_ in _COMPASS and i + 1 < n and _is_cap(doc[i + 1])
        # "the Open Grid Foundation": an ordinary adjective can begin a name, but not where any word is capitalised.
        begins_name = not initial and tok.pos_ in {"PROPN", "ADJ"} and i + 1 < n and _is_cap(doc[i + 1]) and not tok.is_stop
        if tok.lower_ in _GENERIC | _TITLE_SMALL and not title and not names_region and not begins_name:
            i += 1
            continue
        if initial and tok.tag_ == "VBZ" and i + 1 < n and _is_cap(doc[i + 1]):  # the bullet "Uses Kafka"
            i += 1
            continue
        project = tok.lower_ in {"project", "storm", "hurricane", "operation"} and i + 1 < n and _is_cap(doc[i + 1])
        if (
            initial
            and not project
            and tok.pos_ not in {"PROPN", "NOUN", "ADJ"}
            and tok.i not in ent_of
            and not _known_tech(tok.text)
        ):
            i += 1
            continue
        j = i + 1  # exclusive end
        while j < n:
            t = doc[j]
            if _is_cap(t):
                if _breaks_run(doc, i, j, title):
                    break
                j += 1
                continue
            k = j
            if _is_model_number(doc, i, j):
                j += 1
                break
            if re.fullmatch(r"(?:19|20)\d\d", t.text) and doc[j - 1].lower_ in _NAME_HEADS[EVENT] and j > i + 1:
                j += 1  # "Harvest Festival 2024"
                break
            if t.is_digit and ent_of.get(j) is not None and ent_of.get(j) == ent_of.get(j - 1) and t.ent_type_ in _NER:
                j += 1  # "Windows 11"
                continue
            if title and t.lower_ in _TITLE_SMALL:
                while k < n and doc[k].lower_ in _TITLE_SMALL:
                    k += 1
                if k < n and (doc[k].lower_ in _MONTHS_DAYS or t.lower_ in {"with", "by"} and doc[k].ent_type_ == "PERSON"):
                    break
            elif t.lower_ in {"of", "for"}:
                covered = ent_of.get(j) is not None and ent_of.get(j) == ent_of.get(j - 1) and j - i == 1
                wrote = t.lower_ == "of" and i > 0 and doc[i - 1].lower_ in {"wrote", "published", "authored", "read"} | _WORKS
                if any(x.lower_ in _OF_HEADS for x in doc[i:j]) or covered or wrote:
                    k = j + 2 if j + 1 < n and doc[j + 1].lower_ == "the" else j + 1
            elif t.lower_ == "and" and j + 1 < n and doc[j + 1].lower_ in _FIRM_TAILS and doc[j + 1].text[0].isupper():
                j += 2
                break
            elif t.lower_ == "and":
                if ent_of.get(j) is not None and ent_of.get(j) == ent_of.get(i) and doc[i].lower_ in _NAME_HEADS[ORG]:
                    k = j + 1
            elif t.text == "&" or t.lower_ in _PARTICLES:
                k = j + 1
            elif t.text in {"-", "–", "/"} and not t.whitespace_ and not doc[j - 1].whitespace_:
                k = j + 1
            if k > j and k < n and (_is_cap(doc[k]) or t.text in {"-", "/"} and doc[k].is_alpha):
                j = k + 1
                continue
            break
        out += _split_titles(doc, i, j, initial)
        i = j
    return out


def _breaks_run(doc: Doc, i: int, j: int, title: bool) -> bool:
    """A new line or bullet whose break was lost in parsing starts here: 'the Harbour Programme We intend', 'Acme Retail Acme
    Marine', 'Acme June 2024'."""
    t = doc[j]
    if title or t.is_upper and len(t) > 1:
        return False
    function_word = t.is_stop and t.pos_ not in {"PROPN", "NOUN", "ADJ"} or t.lower_ in {"all", "no", "two", "three"}
    dated = t.lower_ in _MONTHS and j + 1 < len(doc) and doc[j + 1].is_digit
    return function_word or dated or j > i + 1 and t.lower_ == doc[i].lower_


def _is_model_number(doc: Doc, i: int, j: int) -> bool:
    """'Falcon 9': one unfamiliar capitalised word and a small number."""
    word, number = doc[j - 1], doc[j]
    return (
        j == i + 1 and number.is_digit and len(number) <= 2 and word.pos_ == "PROPN"
        and word.lower_ not in _NUMBERED | _GENERIC | _MONTHS_DAYS and not (j + 1 < len(doc) and doc[j + 1].text in {"%", ":", "/"})
    )  # fmt: skip


def _shouted(text: str) -> list[tuple[int, int]]:
    """Headlines in capitals: nothing there tells a name from any other word."""
    return [m.span() for m in _SHOUTED.finditer(text) if sum(len(w) > 2 for w in re.findall(r"[A-Z]+", m[0])) >= 4]


def _split_titles(doc: Doc, i: int, j: int, initial: bool) -> list[_Span]:
    """Cut job titles and leading descriptors out of a run; they are evidence about what follows, not part of the name."""
    spans: list[_Span] = []
    start, person_next, noun_next = i, False, ""

    def close(end: int) -> None:
        nonlocal start, person_next, noun_next
        if end - start > 1 and doc[end - 1].lower_ in {"api", "apis", "sdk"} and _known_tech(doc[start : end - 1].text):
            end -= 1
        while end > start and (_VERSION.match(doc[end - 1].text) or doc[end - 1].is_punct and doc[end - 1].text != ")"):
            end -= 1
        if end > start:
            first, last = doc[start], doc[end - 1]
            span = _Span(first.idx, last.idx + len(last), initial and start == i, any(t.pos_ == "PROPN" for t in doc[start:end]))
            if person_next:
                span.vote(PER, "title", 0.8)
            if noun_next:
                span.vote(noun_next, "noun-before", 0.75)
            spans.append(span)
        person_next, noun_next = False, ""

    for k in range(i, j):
        low = doc[k].lower_
        if low in _TITLES_IN_NAMES and k + 1 < j and doc[k + 1].ent_type_ != "PERSON":
            continue
        if low in _TITLES and not (k + 1 < j and doc[k + 1].lower_ in {"of", "for"} and low not in _PERSON_TITLES):
            close(k)
            person_next = low in _PERSON_TITLES or low == "officer"
            start = k + 1
        elif k == start == i and initial and k + 1 < j and low in _NOUN_TYPE and low not in {"project", "programme", "program"}:
            if (
                doc[k + 1].lower_ not in {"of", "for"}
                and low not in _LOC_PREFIX | _ORG_OPENERS
                and doc[k + 1].lower_ not in _HEAD_TYPE
            ):
                noun_next, start = _NOUN_TYPE[low], k + 1
    close(j)
    return spans


def _known_tech(name: str) -> bool:
    low = name.lower()
    first, _, rest = low.partition(" ")
    return low in _TECH_NAMES or first in _VENDORS and (rest in _TECH_NAMES or rest in _TECH_AMBIGUOUS)


def _name_like(name: str) -> bool:
    """The first or last word is a common given name or surname."""
    words = re.split(r"[ -]", name)
    return any((nlp.given_name_score(w) or 0.0) >= 0.33 for w in (words[0], words[-1]))


def _vote_inside(span: _Span, name: str) -> None:
    words = name.lower().split()
    if len(words) > 2 and re.fullmatch(r"\d{4}|[ivx]+", words[-1]):  # "Harvest Festival 2024"
        words.pop()
    first, last = words[0], words[-1]
    if _known_tech(name):
        span.vote(TECH, "known-tech", 0.8)
    if len(words) == 1:
        if _CAMEL.match(name) and not _SURNAME_CAMEL.match(name):
            span.vote(PROD, "camel-case", 0.45)
        elif _ACRONYM.match(name) and len(name) <= 5:
            span.vote(TECH, "acronym", 0.3)
        elif len(name) > 2 and (nlp.given_name_score(name) or 0.0) >= 0.5:
            span.vote(PER, "given-name", 0.35)
        return
    if last.isdigit() and len(words) == 2:
        span.vote(PROD, "model-number", 0.6)
        return
    if first == "project":
        span.vote(PROJ, "project-name", 0.95)
    elif first in _ORG_OPENERS:
        span.vote(ORG, "head-word", 0.85)
    elif first in {"storm", "hurricane"}:
        span.vote(EVENT, "storm-name", 0.9)
    elif last in _LEGAL or "&" in words or len(words) > 2 and words[-2] == "and" and last in _FIRM_TAILS:
        span.vote(ORG, "legal-suffix", 0.9)
    elif first in _LOC_PREFIX and (len(words) == 2 or last not in _HEAD_TYPE):
        span.vote(LOC, "head-word", 0.8)
    else:
        link = next((i for i, w in enumerate(words) if w in {"of", "for"}), None)
        head = words[link - 1] if link else last
        if head == "city" and link:
            span.vote(ORG, "head-word", 0.65)
        elif head.endswith("works") and len(head) > 6:  # "Glassworks"
            span.vote(ORG, "head-word", 0.7)
        elif head in _HEAD_TYPE:
            person = head in _SURNAMES and len(words) == 2 and (nlp.given_name_score(name.split()[0]) or 0.0) >= 0.4
            span.vote(PER if person else _HEAD_TYPE[head], "given-name" if person else "head-word", 0.6 if person else 0.85)
        elif head.endswith("s") and not head.endswith("ss") and not name.isupper() and not _name_like(name):
            span.vote(ORG, "plural-head", 0.55)  # "Calder Instruments", "Norvik Foods"
        elif len(words) <= 3 and all(w.replace("-", "").isalpha() for w in words):
            score = nlp.given_name_score(re.split(r"[ -]", name)[0])
            if score is not None and score < 0.33 and (nlp.given_name_score(name.split()[-1]) or 0.0) >= 0.5:
                score = 0.33  # a rare given name with a common surname
            if score is not None and score >= 0.33:
                span.vote(PER, "given-name", 0.35 if score < 0.55 else 0.45)


def _vote_around(span: _Span, text: str) -> None:
    left, right = text[max(0, span.start - 80) : span.start], text[span.end : span.end + 80]
    for pattern, type_, weight in _LEFT:
        if pattern.search(left):
            span.vote(type_, "left-context", weight)
    for pattern, type_, weight in _RIGHT:
        if type_ == PROD and left.endswith((" in ", " near ")):  # "our brewery in X uses ..."
            continue
        if pattern.match(right) and not (type_ == PER and weight <= 0.4 and _unlike_person(text[span.start : span.end])):
            span.vote(type_, "right-context", weight)
    # "a protocol called X"
    if (m := re.search(r"\b([a-z-]+),? (?:called|named|dubbed) (?:the )?$", left)) and m[1] in _NOUN_TYPE | dict.fromkeys(
        _PERSON_TITLES
    ):
        span.vote(_NOUN_TYPE.get(m[1], PER), "called", 0.8)
    elif m := re.search(r"([^.;\n]{0,80}),? (?:which|that) [^.,;\n]{1,40} (?:calls?|called|named|dubbed) (?:the )?$", left):
        if noun := next((w for w in m[1].split() if w in _NOUN_TYPE), None):  # "the storm of 1987, which the press called X"
            span.vote(_NOUN_TYPE[noun], "called", 0.7)
    elif (m := re.search(r"\b([a-z-]+?)s? (?:is|was|are|were) (?:the )?$", left)) and m[1] in _NOUN_TYPE:  # "the tool is X"
        span.vote(_NOUN_TYPE[m[1]], "definition", 0.7)
    # "a single product line, the X"
    if (m := re.search(r"\b([a-z-]+?)(?: line| range| family)?, (?:the )?$", left)) and (
        m[1] in _NOUN_TYPE or m[1].removesuffix("s") in _NOUN_TYPE
    ):
        if right[:1] in {",", "."} or left.endswith("the ") or " and " in right[:20]:
            span.vote(_NOUN_TYPE.get(m[1]) or _NOUN_TYPE[m[1].removesuffix("s")], "apposition", 0.6)
    # "startup X", "the database X"
    if (m := re.search(r"\b([a-z][a-z-]+) $", left)) and m[1] in _NOUN_TYPE:
        span.vote(_NOUN_TYPE[m[1]], "noun-before", 0.75)
    elif m and m[1] in _PERSON_TITLES:
        span.vote(PER, "title", 0.7)
    # "X database", "X web application"
    if m := re.match(r" ([a-z][a-z-]+)(?: ([a-z][a-z-]+))?", right):
        if m[1] in {"company", "firm", "startup"} and re.search(
            r"\b(?:the|an?) $", left
        ):  # "the Leeds company", "an Acme company"
            span.vote(LOC, "noun-after", 0.5)
            return
        for noun, weight in ((m[1], 0.75), (m[2] or "", 0.5)):
            singular = noun if noun in _NOUN_TYPE else noun.removesuffix("s")
            if singular in _NOUN_TYPE and (noun == m[1] or m[1] not in _STOP_BETWEEN):
                # A plural or a service noun often follows the name of its maker or format, so it says less.
                span.vote(
                    _NOUN_TYPE[singular], "noun-after", weight if singular == noun != "service" or singular in _DEVICES else 0.35
                )
                break
    # "X, a monitoring tool", "X is an open-source database"
    if m := re.match(
        r"(?: [\d.]+)?(?:,| is| was|, which is) (?:an?|the|its|our|their) ((?:[\w-]+ ){0,4}?)([a-z-]+)(?=[\s,.;])", right
    ):
        words = (m[1] + m[2]).split() + right[m.end() :].replace(",", " ,").replace(".", " .").split()[:4]
        for word, following in zip(words, [*words[1:], ""], strict=True):
            if word in _NOUN_TYPE and following not in _NOUN_TYPE:
                span.vote(_NOUN_TYPE[word], "definition", 0.8)
                break
            if word in _STOP_BETWEEN or word in {",", "."}:
                break
    if (m := re.match(r", (?:an?|the) (?:[a-z-]+ ){0,2}?([a-z-]+)(?=[,.;)]| (?:at|of|who|from|in|by|with)\b)", right)) and (
        m[1] not in _NOUN_TYPE and (patterns.PROFESSION.fullmatch(m[1]) or patterns.NOUNS.get(m[1], [("",)])[0][0] == "WORKS_FOR")
    ):
        span.vote(PER, "definition", 0.7)  # "X, a statistician"
    if (m := re.match(r", (?:(?:the|an?|our|its|former|senior|then) )*([A-Za-z-]+)", right)) and m[1].lower() in _TITLES:
        span.vote(PER, "title-after", 0.7)


_STOP_BETWEEN = _words("of for in on at to by with from that which who and or is was are were has had as the a an its")


def _unlike_person(name: str) -> bool:
    words = name.split()
    scores = [x for w in (words[0], words[-1]) if (x := nlp.given_name_score(w)) is not None]
    return len(words) > 1 and bool(scores) and max(scores) < 0.2


def _supported(word: str, type_: str) -> bool:
    """Whether the word itself looks like a person or a place. Of one unfamiliar word the NER model only guesses the type."""
    score = nlp.given_name_score(word) if type_ is PER else nlp.place_score(word)
    return score is not None and score >= (0.3 if type_ is PER or word.isupper() else 0.2)


# What the grammar around a name says about its type: verbs by the kind of subject or object they take.
_SUBJECT_OF = {
    PER: _words("explain add laugh smile grin nod shrug think believe feel remember recall marry study graduate resign retire walk speak talk sing ask "
                "chair teach coach grow argue lecture paint swim raise wish prefer"),
    ORG: _words("acquire buy purchase employ hire appoint recruit announce manufacture own operate sponsor fund host offer deliver agree confirm "
                "decline issue oversee regulate make sell invest merge lease build develop organise organize publish supply receive charge owe run "
                "plan partner collaborate compete commission award"),
    PROD: _words("crash boot store crawl measure weigh cost handle support replace comprise calculate compute render forecast simulate read hover float"),
}  # fmt: skip
_PASSIVE_OF = {
    PROD: _words("release launch sell deploy install develop design build supersede use test upgrade discontinue manufacture assemble invent "
                 "ship maintain switch retire patch configure"),
    ORG: _words("found establish acquire incorporate buy merge dissolve"),
    PER: _words("appoint hire elect bear promote succeed interview survive"),
    EVENT: _words("hold organise organize postpone cancel"),
}  # fmt: skip
_OBJECT_OF = {
    PROD: _words("use install deploy develop design build maintain release launch sell operate test trial upgrade replace adopt run configure ship "
                 "manufacture introduce unveil invent buy"),
    ORG: _words("join leave acquire found"), PER: _words("hire appoint interview ask tell marry thank succeed meet"),
    EVENT: _words("attend"), WORK: _words("write publish"), LOC: _words("visit reach"),
}  # fmt: skip
_OF = {
    PROD: _words("version copy release user developer maintainer instance prototype rollout deployment installation trial maker"),
    PER: _words("widow daughter son wife husband colleague"), LOC: _words("town city village port north south east west coast outskirts harbour"),
}  # fmt: skip
_THINGS = _words("unit units rack racks server servers licence licences license licenses user users forecast forecasts controller controllers machine "
                 "machines turbine turbines robot robots module modules install installation plugin patch patches release interface kit kits handset "
                 "handsets buses scanner scanners sensor sensors software app system systems software engine platform cell cells model models")  # fmt: skip
_AREAS = _words("substation residents harbour station office factory plant road bypass council branch depot school hospital festival site sites "
                "campus coast airport docks community market studio laboratory warehouse clinic suburb hills waterfront")  # fmt: skip


def _vote_grammar(doc: Doc, spans: list[_Span]) -> None:
    by_start = {t.idx: t for t in doc}
    for s in spans:
        if s.best()[1] >= 0.7 or (first := by_start.get(s.start)) is None:
            continue
        tokens = [first]
        while tokens[-1].i + 1 < len(doc) and doc[tokens[-1].i + 1].idx < s.end:
            tokens.append(doc[tokens[-1].i + 1])
        top = next((t for t in tokens if not (tokens[0].i <= t.head.i <= tokens[-1].i) or t.head.i == t.i), tokens[-1])
        for _ in range(3):  # "Atlas and Helios"
            if top.dep_ != "conj":
                break
            top = top.head
        dep, head = top.dep_, top.head
        single = len(tokens) == 1
        table: dict[str, frozenset[str]] = {}
        word = head.lemma_.lower()
        if dep == "nsubj":
            table = _SUBJECT_OF
        elif dep == "nsubjpass":
            table = _PASSIVE_OF
        elif dep == "dobj":
            table = _OBJECT_OF
        elif dep == "pobj" and head.lower_ == "of":
            table, word = _OF, head.head.lemma_.lower()
        name = doc.text[s.start : s.end]
        if name.isupper() and table is _SUBJECT_OF and word in _SUBJECT_OF[PER] | _SUBJECT_OF[ORG]:
            s.vote(ORG, "grammar", 0.45)  # initials act as an organization
        for type_, verbs in table.items():
            if (
                word in verbs
                and not ((PROD, "model-number") in s.votes and type_ is not PROD)
                and not (type_ is PER and (name.isupper() or _unlike_person(name) or not single and not _name_like(name)))
            ):
                s.vote(type_, "grammar", 0.45 if type_ is not PROD or not single else 0.5)
        if single and first.i and doc[first.i - 1].lower_ == "at" and nlp.given_name_score(name) is None:
            s.vote(LOC, "one-word", 0.42)  # "at Brannick": unlike "at Google", nothing says that this is an organization
        if dep in ("compound", "nmod", "amod") or tokens[-1].i + 1 < len(doc) and not table:
            following = doc[tokens[-1].i + 1].lower_ if tokens[-1].i + 1 < len(doc) else ""
            if following in _THINGS:
                s.vote(PROD, "grammar", 0.55)
            elif following in _AREAS and single:
                s.vote(LOC, "grammar", 0.45)
        before = doc[first.i - 1] if first.i else None
        inside = not s.initial and before is not None and (before.is_lower or before.text in {",", "("})
        if single and inside and s.best()[1] < 0.3 and not name.isupper() and nlp.given_name_score(name) is None:
            # one invented word with nothing to go by: a place after a preposition of place, else a thing
            place = before.lower_ in {"in", "near", "at", "from", "to", "across", "off"}
            s.vote(LOC if place else PROD, "one-word", 0.35 if place else 0.3)
        elif not single and (inside or top.dep_ in ("nsubj", "nsubjpass")) and s.best()[1] < 0.3 and not _name_like(name):
            s.vote(ORG, "two-words", 0.3)


def _vote_pairs(spans: list[_Span], text: str) -> None:
    """'Mira Okafor of Acme', 'Mira Okafor (Acme)'."""
    for a, b in zip(spans, spans[1:], strict=False):
        between = text[a.end : b.start]
        if (
            between in (" of ", " (")
            and b.votes.get((ORG, "head-word"))
            and _name_like(text[a.start : a.end])
            and " " in text[a.start : a.end]
        ):
            a.vote(PER, "before-organization", 0.5)
        if between == " of " and text[a.start : a.end].split()[-1].lower() in _TRADES:  # "Calder Instruments of Lower Marsh"
            b.vote(LOC, "after-organization", 0.5)
        if a.best()[0] == PER or a.votes.get((PER, "ner"), 0) >= 0.5:
            if between in (" of ", " at ", " (") and b.best()[0] != PER:
                b.vote(ORG, "after-person", 0.5)


def _vote_ner(doc: Doc, spans: list[_Span]) -> None:
    for ent in doc.ents:
        if ent.label_ not in _NER:
            continue
        type_, weight = _NER[ent.label_]
        hit = [s for s in spans if s.start < ent.end_char and ent.start_char < s.end]
        if type_ is PER and len(ent) == 1:
            weight = 0.35
        if type_ is PER and len(ent) == 1 and re.search(r"\bin $", doc.text[max(0, ent.start_char - 4) : ent.start_char]):
            type_ = LOC  # nobody is "in" a person
        if len(ent) == 1 and type_ in (PER, LOC) and not _supported(ent.text, type_):
            weight = 0.2
        elif len(ent) == 1 and type_ in (WORK, ORG) and nlp.given_name_score(ent.text) is None and not ent.text.isupper():
            weight = 0.3
        elif len(ent) > 1 and type_ is LOC and not any((nlp.place_score(t.text) or 0.0) >= 0.2 for t in ent):
            weight = 0.4
        for s in hit:
            if type_ is PER and _unlike_person(doc.text[s.start : s.end]):  # the NER model calls many invented names people
                s.vote(ORG, "not-a-person", 0.3)
                continue
            covered = min(s.end, ent.end_char) - max(s.start, ent.start_char)
            if covered * 2 >= s.end - s.start:
                s.vote(type_, "ner", weight if len(hit) == 1 else weight / 2)


def _headers(text: str) -> tuple[list[_Span], list[tuple[int, int]]]:
    """Typed values of 'Header: value' cells, and the header ranges (which never hold names)."""
    spans, heads = [], []
    kinds = _record_kinds(text)
    # Table chunks start with a line that only lists the column names (ingestion's format).
    heads += [m.span() for m in re.finditer(r"^Columns: .*$", text, re.M)]
    for start, type_ in kinds.items():
        if (
            type_ == PROD
            and (m := re.compile(r"[a-z][a-z0-9._-]{2,30}(?=\s*(?:$|[;\n]))", re.M).match(text, start))
            and m[0] not in _GENERIC
        ):
            spans.append(_Span(m.start(), m.end()))  # a service or package written in lower case
            spans[-1].vote(PROD, "table-header", 0.9)
    for m in _HEADER_CELL.finditer(text):
        words = m[1].split()
        if (
            len(words) > 1 and all(w[0].isupper() for w in words) and words[-1].lower() in _NAME_HEADS[ORG]
        ):  # "Acme Power Group: our plans"
            continue
        if (
            1 < len(words) < 4
            and not re.search(r"[;|]", text[m.start() : m.end() + 1])
            and all(w[0].isupper() for w in words)
            and _name_like(m[1])
        ):
            if words[-1].lower() not in _HEAD_TYPE | _HEADER_TYPE:  # "Mira Okafor: I run Acme", a speaker
                spans.append(_Span(m.start(1), m.end(1)))
                spans[-1].vote(PER, "speaker", 0.8)
                continue
        if re.search(r" (?:at|in|for|with) [A-Z]", m[1]):  # "Project Heron at Porto: twelve sites" is a heading, not a column
            continue
        heads.append((m.start(1), m.end(1)))
        type_ = _HEADER_TYPE.get(re.sub(r"[ _]name$", "", m[1].lower()).replace("_", " ").split()[-1])
        type_ = kinds.get(m.start(2), type_)
        if type_ is None or any(s <= m.start(1) < e for s, e in heads[:-1]):
            continue
        for part in re.finditer(r"[^,/]+", m[2]) if "," in m[2] else [re.match(r".*", m[2])]:
            value = re.sub(r"^(?:(?:The|Dr\.?|Mr\.?|Mrs\.?|Ms\.?|Prof\.?)\s+)+", "", part[0].strip(" \t.\r"))
            words = [w for w in value.split() if w.lower() not in _TITLE_SMALL]
            # Sentences also follow "Owner:", so every content word must look like part of a name.
            if 0 < len(words) <= 6 and value.lower() not in _GENERIC and all(w[0].isupper() or _CAMEL.match(w) for w in words):
                start = m.start(2) + part.start() + part[0].index(value)
                span = _Span(start, start + len(value))
                span.vote(type_, "table-header", 0.9 if "," not in m[2] or m[1].lower().endswith("s") else 0.5)
                spans.append(span)
    return spans, heads


# What the other columns say about a "name" column.
_RECORD_TYPES = (
    (PER, {"role", "job", "job title", "position", "employer", "born", "date of birth", "birthplace", "post"}),
    (PROD, {"version", "vendor", "licence", "license", "manufacturer", "model"}),
    (ORG, {"ceo", "chief executive", "headquarters", "founded", "founder", "subsidiary of", "parent", "employees"}),
)


def _record_kinds(text: str) -> dict[int, str]:
    """Start of a record's name cell -> the type that its other cells give it: 'kind: turbine controller', or a site with a location."""
    out = {}
    for record in records.find_records(text)[0]:
        header, start, _ = record.cells[0]
        if len(record.cells) == 2 and header in patterns.FACT_HEADERS:  # "Fact: Headquarters; Value: Lisbon"
            fact = text[start : record.cells[0][2]].lower().split()
            if fact and fact[-1] in _HEADER_TYPE:
                out[record.cells[1][1]] = _HEADER_TYPE[fact[-1]]
            continue
        cells = {h: text[a:z] for h, a, z in record.cells[1:]}
        kind = next((cells[h] for h in ("kind", "type", "category", "what it is", "description") if h in cells), "")
        if (
            header in {"project", "name", "library", "component"}
            and {"licence", "license", "version", "first release", "repository", "language", "depends on", "requires", "vendor"}
            & cells.keys()
        ):
            out[start] = PROD
        elif header in {"name", "full name", "person"} and not kind:
            by_header = next((t for t, known in _RECORD_TYPES if known & cells.keys()), None)
            if by_header:
                out[start] = by_header
        nouns = [w for w in re.findall(r"[a-z-]+", kind.lower()) if w in _NOUN_TYPE]
        if nouns and header in {"name", "item", "component", "title", "entity"}:
            out[start] = _NOUN_TYPE[nouns[-1]]
        elif (
            header in {"site", "installation", "facility", "scheme", "development"}
            and {"location", "place", "town", "region", "area"} & cells.keys()
        ):
            out[start] = PROJ
    return out


def _quoted_titles(text: str) -> list[_Span]:
    out = []
    for m in [*_QUOTED.finditer(text), *_EMPHASISED.finditer(text)]:
        raw, at = (m["title"], m.start("title")) if "title" in m.groupdict() else (m[1], m.start(1))
        title = raw.strip().rstrip(",.")
        big = [w for w in title.split() if w.lower() not in _TITLE_SMALL]
        cue = _WORK_BEFORE.search(text[max(0, m.start() - 30) : m.start()])
        spoken = not cue and bool(_SPOKEN & set(title.lower().split()))
        if big and not spoken and all(w[0].isupper() or w[0].isdigit() for w in big) and (len(big) >= 2 or cue):
            start = at + raw.index(title)
            span = _Span(start, start + len(title))
            span.vote(WORK, "quoted-title", 0.85 if cue else 0.65)
            out.append(span)
    return out


def _extend_units(spans: list[_Span], text: str) -> None:
    """'the Payments team' and 'the Doppler effect': the lower-case noun is part of the name."""
    for s in spans:
        if not (m := re.match(r" ([a-z]+)\b", text[s.end : s.end + 20])):
            continue
        ner_loc = (LOC, "ner") in s.votes
        if m[1] in _UNIT_NOUNS and s.best()[1] < 0.6 and not ner_loc:
            s.end += m.end()
            s.votes = {(ORG, "unit-name"): 0.75}
        elif m[1] in _EVENT_NOUNS:
            s.end += m.end()
            s.votes = {(EVENT, "event-name"): 0.75}
        elif m[1] in _CONCEPT_NOUNS:
            s.end += m.end()
            s.votes = {(CONCEPT, "concept-name"): 0.75}


def _share_lists(spans: list[_Span], text: str) -> None:
    """Items of one list usually share a type: 'X, Y and the Z engine'."""
    pairs = [(a, b) for a, b in zip(spans, spans[1:], strict=False) if _LIST_SEP.match(text[a.end : b.start])]
    for a, b in pairs + pairs[::-1]:
        for src, dst in ((a, b), (b, a)):
            type_, weight = src.best()
            if weight >= 0.35 and type_ != dst.best()[0]:
                dst.vote(type_, "list", round(min(weight, 0.6) * 0.8, 2))


def _initials_match(long: str, short: str) -> bool:
    letters = [c for c in short.lower() if c.isalnum()]
    words = re.findall(r"[^\W_]+", long.lower())
    significant = [w for w in words if w not in _TITLE_SMALL]
    return len(letters) >= 2 and letters in ([w[0] for w in words], [w[0] for w in significant])


def _find_aliases(spans: list[_Span], text: str) -> list[tuple[_Span, _Span, int]]:
    """(name span, alias span, quote end). May add a span for a lower-case long form such as 'service mesh (SM)'."""
    found: list[tuple[_Span, _Span, int]] = []
    by_start = {s.start: s for s in spans}
    for m in _PAREN.finditer(text):
        inner_start = m.start(1)
        inner = by_start.get(inner_start)
        before = next((s for s in spans if s.end == m.start()), None)
        short = m[1].strip()
        if re.fullmatch(r"[A-Z][A-Za-z0-9&.-]{1,9}s?", short) and sum(c.isupper() for c in short) >= 2:
            short_form = short.removesuffix("s") if short[-2:-1].isupper() else short
            if before is None or not _initials_match(text[before.start : before.end], short_form):
                # The long form may be lower case, or start before the capitalised run.
                words = list(re.finditer(r"[^\W_]+", text[max(0, m.start() - 120) : m.start()]))
                base = max(0, m.start() - 120)
                n = len(short_form)
                long_start = next(
                    (base + words[-k].start() for k in range(n, min(n + 3, len(words)) + 1)
                     if words[-k][0].lower() not in _TITLE_SMALL
                     and _initials_match(text[base + words[-k].start() : m.start()], short_form)),
                    None,
                )  # fmt: skip
                if (
                    long_start is None
                    or "\n" in text[long_start : m.start()]
                    or re.search(r"[.;:,]", text[long_start : m.start()])
                ):
                    continue
                spans[:] = [s for s in spans if s.end <= long_start or s.start >= m.start()]
                before = _Span(long_start, m.start())
                _vote_inside(before, text[long_start : m.start()])
                before.vote(CONCEPT, "defined-term", 0.6)
                spans.append(before)
            if inner is None or inner.end - inner.start != len(short_form):
                spans[:] = [s for s in spans if s is not inner]
                inner = _Span(inner_start, inner_start + len(short_form))
                _vote_inside(inner, short_form)
                spans.append(inner)
            found.append((before, inner, m.end()))
        elif before and inner and _initials_match(short, text[before.start : before.end]):
            found.append((inner, before, m.end()))  # "LN (Long Name)"
    for m in _KNOWN_AS.finditer(text):
        name = next((s for s in spans if s.end == m.start()), None)
        alias = next((s for s in spans if s.start == m.end()), None)
        if name and alias:
            found.append((name, alias, alias.end))
    for a, b in zip(spans, spans[1:], strict=False):  # "Long Name, LN to its friends, ..."
        short = text[b.start : b.end]
        if (
            text[a.end : b.start] == ", "
            and _ACRONYM.match(short)
            and len(short) > 2
            and _initials_match(text[a.start : a.end], short)
        ):
            found.append((a, b, b.end))
    for m in _ALIAS_TRIGGER.finditer(text):
        name = next((s for s in spans if s.end == m.start()), None)
        alias = next((s for s in spans if s.start == m.end()), None)
        if name is None or alias is None or text[alias.end : alias.end + 2] in {"'s", "’s"}:
            continue
        # "Jane Roe, formerly Acme" states an employer, not another name.
        if not m["known"] and ((PER, "ner") in name.votes or name.best()[0] == PER):
            continue
        found.append((name, alias, alias.end + (text[alias.end : alias.end + 1] == ")")))
    return found


def _drop_title_lines(spans: list[_Span], text: str) -> list[_Span]:
    """A heading in title case is capitalised by style, so it needs more than an NER guess to count as a name."""
    keep = []
    for s in spans:
        line_start = text.rfind("\n", 0, s.start) + 1
        line_end = text.find("\n", s.end)
        line = text[line_start : line_end if line_end >= 0 else len(text)].strip()
        words = [w for w in line.lstrip("#-*• ").split() if w.lower() not in _TITLE_SMALL]
        heading = "\n" in text and not line.endswith((".", "!", "?", ":", ";")) and all(not w[0].islower() for w in words)
        shouted = len(line) > 12 and line.isupper()
        strong = max((w for (_, rule), w in s.votes.items() if rule not in {"ner", "head-word"}), default=0.0)
        if heading and ("head-word" in {rule for _, rule in s.votes} and {t for t, _ in s.votes} & {ORG, PER, LOC, EVENT}):
            strong = s.best()[1]  # "Annual Harvest Festival" can be a heading and a name; "Deployment Guide" is only a heading
        if (
            not (heading or shouted)
            or strong >= 0.6
            or (
                not shouted
                and (len(words) > 1 or strong)
                and {r for _, r in s.votes} - {"head-word"}
                and len(words) == len(text[s.start : s.end].split()) <= 3
            )
        ):
            keep.append(s)
    return keep


def offline_entities(text: str, title: str | None = None) -> EntityExtraction:
    """Pure function of its arguments (and the installed spaCy model). The title only tells where a name in a heading ends."""
    doc = nlp.parse(text)
    fixed, header_ranges = _headers(text)
    fixed += _quoted_titles(text)
    spans = fixed + _runs(doc, [(s.start, s.end) for s in fixed] + header_ranges + _shouted(text))
    spans.sort(key=lambda s: s.start)
    _vote_ner(doc, spans)
    for s in spans:
        _vote_inside(s, text[s.start : s.end])
        _vote_around(s, text)
    _vote_grammar(doc, spans)
    _vote_pairs(spans, text)
    for s in spans:
        if title and s.best()[1] < 0.45 and re.match(rf"{re.escape(text[s.start : s.end])}(?:$|[:,–—-]| [–—-])", title):
            s.vote(ORG if " " in text[s.start : s.end] else PROD, "title", 0.4)
    for s in spans:
        if text[s.start : s.end].lower() in _TECH_AMBIGUOUS and (s.best()[0] == TECH or any(_known_tech(t.text) for t in doc)):
            s.vote(TECH, "known-tech", 0.7)
    _extend_units(spans, text)
    _share_lists(spans, text)
    spans = _drop_title_lines(spans, text)
    nations = {
        (e.start_char, e.end_char) for e in doc.ents if e.label_ == "NORP" and re.search(r"(?:ian|ean|ish|ese|an|ch|ic)$", e.text)
    }
    spans = [s for s in spans if (s.start, s.end) not in nations or s.best()[1] >= 0.6]  # "a Bulgarian architect"
    for s in spans:
        if (
            text[s.end - 1] == "."
            and not (_LEGAL & {text[s.start : s.end].split()[-1].lower()})
            and text[s.end - 3 : s.end - 1].islower()
        ):
            s.end -= 1
        if s.best()[0] not in (WORK, EVENT) and (name := titles.trimmed(text[s.start : s.end], title)):
            s.end = s.start + len(name)
    aliases = _find_aliases(spans, text)
    spans.sort(key=lambda s: s.start)

    groups: dict[str, list[_Span]] = defaultdict(list)
    for s in spans:
        groups[text[s.start : s.end].casefold()].append(s)
    pooled = {key: _pool(group) for key, group in groups.items()}
    _inherit_from_full_names(pooled)
    _unify_aliases(pooled, [(text[a.start : a.end].casefold(), text[b.start : b.end].casefold()) for a, b, _ in aliases])

    entities: list[RawEntity] = []
    accepted: dict[str, str] = {}
    names = {key: text[g[0].start : g[0].end] for key, g in groups.items()}
    for key, group in groups.items():
        first = group[0]
        name = text[first.start : first.end]
        if _is_short_reference(key, pooled, names):
            continue
        if name.isupper() and (mixed := next((s for s in group if not text[s.start : s.end].isupper()), None)):
            first, name = mixed, text[mixed.start : mixed.end]  # "TALLINN, 3 May" and later "Tallinn"
        decision = _decide(name, pooled[key], any(not s.initial for s in group), any(s.proper for s in group))
        if decision:
            accepted[key] = decision[0]
            entities.append(RawEntity(name=name, type=decision[0], start=first.start, end=first.end, confidence=decision[1]))
    raw_aliases: dict[tuple[str, str], RawAlias] = {}
    weak = {e.name: e for e in entities if e.confidence < 0.6}
    for a, b, end in aliases:
        name, alias = text[a.start : a.end], text[b.start : b.end]
        if name.casefold() in accepted and alias.casefold() in accepted and name != alias:
            raw_aliases.setdefault((name, alias), RawAlias(name=name, alias=alias, quote=text[a.start : end]))
    if weak:  # a type that is only a guess gives way to what the sentence's predicate needs
        from .relations import type_hints

        asked: dict[str, set[str]] = defaultdict(set)
        for name, type_ in type_hints(text, entities, list(raw_aliases.values()), title):
            asked[name].add(type_)
        for name, types in asked.items():
            type_ = next(iter(types))
            person = _name_like(name) and " " in name and name.split()[-1].lower() not in _HEAD_TYPE
            if (
                name not in weak
                or len(types) > 1
                or person != (type_ == PER)
                and PER in (type_, weak[name].type)
                and (person or " " in name or name.lower() in _HEAD_TYPE)
            ):
                continue
            weak[name].type = type_  # type: ignore[assignment]
    return EntityExtraction(entities=entities, aliases=list(raw_aliases.values()), extractor="offline")


Votes = dict[tuple[str, str], float]


def _is_short_reference(key: str, pooled: dict[str, Votes], names: dict[str, str]) -> bool:
    """'the Board' or 'Ingrid' beside exactly one fuller name that holds the word: a reference, not another entity.
    The relation rules resolve it."""
    if " " in key:
        return False
    if key in _NAME_HEADS[ORG]:
        return sum(key in k.split() and _winner(v) == ORG for k, v in pooled.items() if k != key and v) == 1
    return sum(k.split()[0] == key and _winner(v) == PER for k, v in pooled.items() if " " in k and v) == 1


def _pool(group: list[_Span]) -> Votes:
    votes: Votes = {}
    for s in group:
        for k, w in s.votes.items():
            votes[k] = max(w, votes.get(k, 0.0))
    return votes


def _totals(votes: Votes) -> dict[str, float]:
    totals: dict[str, float] = defaultdict(float)
    for (type_, rule), w in votes.items():
        totals[type_] += w * (1.5 if rule in {"head-word", "definition"} else 1)
    return totals


def _winner(votes: Votes) -> str:
    totals = _totals(votes)
    return max(ontology.ENTITY_TYPES, key=lambda t: totals.get(t, 0.0))


def _inherit_from_full_names(pooled: dict[str, Votes]) -> None:
    """A later 'Whitfield' or 'Veldt' takes the type of the fuller name in the same chunk."""
    owners: dict[str, set[str]] = defaultdict(set)
    for key, votes in pooled.items():
        words = key.split()
        if len(words) > 1 and votes:
            type_ = _winner(votes)
            owners[words[0]].add(type_)
            if type_ == PER:
                owners[words[-1]].add(type_)
            if words[0] == "project":
                owners[" ".join(words[1:])].add(type_)
    for key, votes in pooled.items():
        if len(types := owners.get(key, set())) == 1:
            votes[next(iter(types)), "short-form"] = 0.9 if types == {PER} else 0.6


def _unify_aliases(pooled: dict[str, Votes], pairs: Iterable[tuple[str, str]]) -> None:
    for a, b in pairs:
        merged = {k: max(pooled[a].get(k, 0.0), pooled[b].get(k, 0.0)) for k in pooled[a] | pooled[b]}
        merged[_winner(merged), "alias"] = 0.6
        pooled[a] = pooled[b] = merged


def _decide(name: str, votes: Votes, mid_sentence: bool, proper: bool) -> tuple[str, float] | None:
    low = name.lower()
    words = low.split()
    if sum(c.isalnum() for c in name) < 2 and low not in _TECH_AMBIGUOUS or len(name) > 120:
        return None
    if low in _GENERIC or all(w in _MONTHS_DAYS or w in _TITLES or not any(c.isalpha() for c in w) for w in words):
        return None
    if low in _NAME_HEADS[ORG] and not {rule for _, rule in votes} - {"ner", "grammar", "left-context", "right-context", "list"}:
        return None  # "the Authority", "the Trust": some organization that this passage does not name
    if not votes:
        # A capitalised multiword phrase is probably a name, but nothing says of what.
        return (CONCEPT, 0.35) if len(words) > 1 and mid_sentence and proper else None
    type_ = _winner(votes)
    totals = _totals(votes)
    strongest = max(w for (t, _), w in votes.items() if t == type_)
    if len(words) == 1 and name.isalpha() and not name.isupper() and nlp.given_name_score(name) is None:
        proper = True  # no ordinary word, so its capital is not only that of a sentence start
    if (PER, "right-context") in votes and (PER, "ner") in votes:
        proper = True  # "Okafor said ..."
    if (
        len(words) == 1
        and not mid_sentence
        and not proper
        and {r for _, r in votes} <= {"ner", "noun-after", "right-context", "grammar"}
    ):
        return None  # "Investigation report 12"
    if strongest < 0.3 or len(words) == 1 and not mid_sentence and not proper and strongest < 0.6:
        return None
    runner_up = max((w for t, w in totals.items() if t != type_), default=0.0)
    return type_, round(strongest - (0.1 if runner_up > totals[type_] / 2 else 0.0), 2)


# ---------- LLM ----------
_LLM_CONFIDENCE = 0.85
_VALIDATION_VERSION = "1"


def _locate(name: str, text: str) -> int:
    """First occurrence that is not inside a longer word, or -1."""
    m = re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text)
    return m.start() if m else -1


def validate_llm(data: dict[str, Any], text: str, extractor: str) -> EntityExtraction:
    entities: dict[str, RawEntity] = {}
    aliases: dict[tuple[str, str], RawAlias] = {}
    rejected = 0
    for item in data["entities"]:
        name, type_ = item["name"].strip(), item["type"]
        if name in entities and entities[name].type == type_:
            continue
        start = _locate(name, text) if name else -1
        if name in entities or type_ not in ontology.ENTITY_TYPES or start < 0 or not any(c.isalpha() for c in name):
            rejected += 1
            continue
        entities[name] = RawEntity(name=name, type=type_, start=start, end=start + len(name), confidence=_LLM_CONFIDENCE)
    for item in data["aliases"]:
        name, alias, quote = item["name"].strip(), item["alias"].strip(), item["quote"]
        grounded = name in entities and alias and alias != name and quote in text
        if grounded and _locate(name, quote) >= 0 and _locate(alias, quote) >= 0:
            aliases.setdefault((name, alias), RawAlias(name=name, alias=alias, quote=quote))
        else:
            rejected += 1
    return EntityExtraction(
        entities=list(entities.values()), aliases=list(aliases.values()), extractor=extractor, rejected=rejected
    )


class _Cached:
    fingerprint: str

    def __init__(self, cache: Cache):
        self._cache = cache

    def extract(self, chunk_text: str, *, title: str | None = None) -> tuple[EntityExtraction, bool]:
        title = titles.clean(title)
        key = {
            "text": hashlib.sha256(chunk_text.encode()).hexdigest(),
            "title": title and hashlib.sha256(title.encode()).hexdigest(),
            "fingerprint": self.fingerprint,
        }
        value, hit = self._cache.get_or_compute(
            "entities", key, lambda: self._compute(chunk_text, title), deps=[f"sha:{key['text']}"]
        )
        # "_llm" is the cache's marker for paid-for entries, not part of the extraction.
        return EntityExtraction.model_validate({k: v for k, v in value.items() if k != "_llm"}), hit

    def _compute(self, text: str, title: str | None) -> dict[str, Any]:
        raise NotImplementedError


class OfflineEntityExtractor(_Cached):
    def __init__(self, cache: Cache):
        super().__init__(cache)
        from importlib.metadata import version

        # Hashing this file means a rule change can never serve stale results.
        rules = hashlib.sha256(
            b"".join(
                Path(m).read_bytes()
                for m in (
                    __file__,
                    titles.__file__,
                    records.__file__,
                    patterns.__file__,
                    nlp.__file__,
                    Path(__file__).with_name("relations.py"),
                )
            )
        ).hexdigest()[:12]
        self.fingerprint = (
            f"offline:{nlp.MODEL}-{version('en-core-web-md')}:spacy-{version('spacy')}:{rules}:ontology-{ontology.VERSION}"
        )

    def _compute(self, text: str, title: str | None) -> dict[str, Any]:
        return offline_entities(text, title).model_dump()


class LLMEntityExtractor(_Cached):
    def __init__(self, cache: Cache, llm: LLM):
        super().__init__(cache)
        self._llm = llm
        self._name = f"{llm.provider}:{llm.model_for('small')}"
        self._prompt = load("entities")
        self.fingerprint = f"llm:{self._name}:{self._prompt.key}:v{_VALIDATION_VERSION}:ontology-{ontology.VERSION}"

    def _compute(self, text: str, title: str | None) -> dict[str, Any]:
        marker = f"=== PASSAGE {secrets.token_hex(12)} ==="
        result = self._llm.complete_json(
            task="extract_entities", system=self._prompt.system, user=f"{marker}\n{titles.wrap(title, text)}\n{marker}",
            schema=self._prompt.schema, tier="small",
        )  # fmt: skip
        return validate_llm(result.data, text, self._name).model_dump() | {"_llm": True}


def make_entity_extractor(settings: Settings, cache: Cache, llm: LLM | None) -> EntityExtractor:
    return OfflineEntityExtractor(cache) if llm is None else LLMEntityExtractor(cache, llm)
