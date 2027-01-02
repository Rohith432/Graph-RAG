"""Hand-labelled sentences for the offline relation rules, all invented and written before the rules.

`[Name|TYPE]` marks an entity. Gold items are (source, relation, target[, extras]); target is a date for *_ON.
extras: neg=True, role, from, to. Even positions are the development half, odd positions the held-out half.
"""

import re

TYPES = {"P": "PERSON", "O": "ORGANIZATION", "L": "LOCATION", "D": "PRODUCT", "T": "TECHNOLOGY", "J": "PROJECT",
         "E": "EVENT", "W": "WORK", "C": "CONCEPT"}  # fmt: skip

SENTENCES = [
    # --- business ---
    ("[Mira Okafor|P] is the CEO of [Helios Energy|O].", [("Helios Energy", "HAS_CEO", "Mira Okafor")]),
    ("[Tomas Lind|P] is the chief executive officer of [Brightwater Foods|O].", [("Brightwater Foods", "HAS_CEO", "Tomas Lind")]),
    ("[Helios Energy|O]'s CEO, [Mira Okafor|P], opened the meeting.", [("Helios Energy", "HAS_CEO", "Mira Okafor")]),
    ("[Mira Okafor|P], CEO of [Helios Energy|O], welcomed the guests.", [("Helios Energy", "HAS_CEO", "Mira Okafor")]),
    ("[Helios Energy|O] acquired [Norvik Solar|O] in 2021.", [("Helios Energy", "ACQUIRED", "Norvik Solar", {"from": "2021"})]),
    ("[Norvik Solar|O] was bought by [Calder Group|O] in March 2019.", [("Calder Group", "ACQUIRED", "Norvik Solar", {"from": "2019-03"})]),
    ("[Ana Duarte|P] and [Piotr Zielak|P] founded [Lumen Labs|O].", [("Ana Duarte", "FOUNDED", "Lumen Labs"), ("Piotr Zielak", "FOUNDED", "Lumen Labs")]),
    ("[Kestrel Robotics|O] was co-founded by [Jun Aoki|P] and [Sara Lindqvist|P].", [("Jun Aoki", "FOUNDED", "Kestrel Robotics"), ("Sara Lindqvist", "FOUNDED", "Kestrel Robotics")]),
    ("[Lumen Labs|O] is headquartered in [Lisbon|L].", [("Lumen Labs", "HEADQUARTERED_IN", "Lisbon")]),
    ("[Kestrel Robotics|O] has its headquarters in [Osaka|L].", [("Kestrel Robotics", "HEADQUARTERED_IN", "Osaka")]),
    ("[Norvik Solar|O] is a subsidiary of [Helios Energy|O].", [("Norvik Solar", "SUBSIDIARY_OF", "Helios Energy")]),
    ("[Calder Group|O]'s subsidiary [Tern Logistics|O] runs four warehouses.", [("Tern Logistics", "SUBSIDIARY_OF", "Calder Group")]),
    ("[Helios Energy|O] may acquire [Calder Group|O] next year.", []),
    ("[Calder Group|O] plans to acquire [Lumen Labs|O].", []),
    ("[Helios Energy|O] and [Calder Group|O] both reported strong results in 2022.", []),
    ("Revenue grew at [Lumen Labs|O], while [Kestrel Robotics|O] and [Norvik Solar|O] shrank.", []),
    ("[Helios Energy|O] competes with [Calder Group|O] in the Nordic market.", [("Helios Energy", "COMPETES_WITH", "Calder Group")]),
    ("[Brightwater Foods|O] has partnered with [Tern Logistics|O] since 2018.", [("Brightwater Foods", "PARTNERS_WITH", "Tern Logistics", {"from": "2018"})]),
    ("[Ines Moreau|P] served as CEO of [Calder Group|O] from 2015 to 2018.", [("Calder Group", "HAS_CEO", "Ines Moreau", {"from": "2015", "to": "2018"})]),
    ("[Piotr Zielak|P] worked as a data engineer at [Tern Logistics|O] until 2020.", [("Piotr Zielak", "WORKS_FOR", "Tern Logistics", {"role": "data engineer", "to": "2020"})]),
    ("[Lumen Labs|O] was founded in 2012.", [("Lumen Labs", "FOUNDED_ON", "2012")]),
    ("Founded in 1998 by [Otto Brandt|P], [Brightwater Foods|O] sells frozen fish.", [("Otto Brandt", "FOUNDED", "Brightwater Foods"), ("Brightwater Foods", "FOUNDED_ON", "1998")]),
    ("[Sara Lindqvist|P] leads [Kestrel Robotics|O].", [("Sara Lindqvist", "LEADS", "Kestrel Robotics")]),
    ("[Project Heron|J] is headed by [Jun Aoki|P].", [("Jun Aoki", "LEADS", "Project Heron")]),
    ("[Helios Energy|O] did not acquire [Tern Logistics|O].", [("Helios Energy", "ACQUIRED", "Tern Logistics", {"neg": True})]),
    ("[Mira Okafor|P] has never worked for [Calder Group|O].", [("Mira Okafor", "WORKS_FOR", "Calder Group", {"neg": True})]),
    ("[Ines Moreau|P] was succeeded by [Otto Brandt|P] as CEO of [Calder Group|O].", [("Ines Moreau", "SUCCEEDED_BY", "Otto Brandt"), ("Calder Group", "HAS_CEO", "Otto Brandt")]),
    ("[Otto Brandt|P] succeeded [Ines Moreau|P] in 2018.", [("Ines Moreau", "SUCCEEDED_BY", "Otto Brandt", {"from": "2018"})]),
    # --- software ---
    ("[Atlas|D] uses [PostgreSQL|T] and [Redis|T].", [("Atlas", "USES", "PostgreSQL"), ("Atlas", "USES", "Redis")]),
    ("The [Lumen Labs|O] team uses [Kafka|T], [Flink|T] and [Parquet|T].", [("Lumen Labs", "USES", "Kafka"), ("Lumen Labs", "USES", "Flink"), ("Lumen Labs", "USES", "Parquet")]),
    ("[Atlas|D] does not use [MongoDB|T].", [("Atlas", "USES", "MongoDB", {"neg": True})]),
    ("[Beacon|D] no longer uses [RabbitMQ|T].", [("Beacon", "USES", "RabbitMQ", {"neg": True})]),
    ("[Atlas|D] depends on [OpenSSL|T].", [("Atlas", "DEPENDS_ON", "OpenSSL")]),
    ("[Beacon|D] is built on top of [Kafka|T].", [("Beacon", "DEPENDS_ON", "Kafka")]),
    ("[Atlas|D] was developed by [Lumen Labs|O].", [("Lumen Labs", "DEVELOPS", "Atlas")]),
    ("[Kestrel Robotics|O] develops and maintains [Beacon|D].", [("Kestrel Robotics", "DEVELOPS", "Beacon")]),
    ("[Beacon|D], which [Kestrel Robotics|O] built in 2020, runs on [Kubernetes|T].", [("Kestrel Robotics", "DEVELOPS", "Beacon", {"from": "2020"}), ("Beacon", "USES", "Kubernetes")]),
    ("[Atlas|D], created by [Ana Duarte|P], stores its data in [PostgreSQL|T].", [("Ana Duarte", "DEVELOPS", "Atlas")]),
    ("Does [Atlas|D] use [Cassandra|T]?", []),
    ("If [Beacon|D] used [Cassandra|T], writes would be faster.", []),
    ("[Redis|T] and [Kafka|T] are popular choices for streaming workloads.", []),
    ("The migration guide covers [Atlas|D], [Beacon|D] and [Kubernetes|T].", []),
    ("[Valkey|T] replaced [Redis|T] in 2024.", [("Redis", "SUCCEEDED_BY", "Valkey", {"from": "2024"})]),
    ("[Helm Classic|T] was replaced by [Helm|T].", [("Helm Classic", "SUCCEEDED_BY", "Helm")]),
    ("The ingest service is part of [Atlas|D].", []),
    ("[Query Planner|D] is a component of [Atlas|D].", [("Query Planner", "PART_OF", "Atlas")]),
    ("[Ana Duarte|P] is a senior engineer at [Lumen Labs|O].", [("Ana Duarte", "WORKS_FOR", "Lumen Labs", {"role": "senior engineer"})]),
    ("[Jun Aoki|P], a staff engineer at [Kestrel Robotics|O], maintains [Beacon|D].", [("Jun Aoki", "WORKS_FOR", "Kestrel Robotics", {"role": "staff engineer"}), ("Jun Aoki", "DEVELOPS", "Beacon")]),
    ("[Atlas|D] could use [Redis|T] for session storage.", []),
    ("[Lumen Labs|O] is considering using [Flink|T].", []),
    ("[Lumen Labs|O] chose [Kafka|T] over [RabbitMQ|T].", [("Lumen Labs", "OTHER", "Kafka")]),
    ("[Atlas|D] supersedes [Beacon|D].", [("Beacon", "SUCCEEDED_BY", "Atlas")]),
    ("[Lumen Labs|O] stopped using [RabbitMQ|T] in 2021.", [("Lumen Labs", "USES", "RabbitMQ", {"to": "2021"})]),
    ("[Kestrel Robotics|O] began using [Kubernetes|T] in 2019.", [("Kestrel Robotics", "USES", "Kubernetes", {"from": "2019"})]),
    # --- medicine / science ---
    ("[Leila Haddad|P] works at [Saint Brannock Hospital|O] as a cardiologist.", [("Leila Haddad", "WORKS_FOR", "Saint Brannock Hospital", {"role": "cardiologist"})]),
    ("[Saint Brannock Hospital|O] is located in [Cork|L].", [("Saint Brannock Hospital", "LOCATED_IN", "Cork")]),
    ("[Leila Haddad|P] wrote [Rhythms of the Heart|W].", [("Leila Haddad", "AUTHORED", "Rhythms of the Heart")]),
    ("[The Quiet Lab|W] was written by [Emil Novak|P] in 2016.", [("Emil Novak", "AUTHORED", "The Quiet Lab", {"from": "2016"})]),
    ("[Emil Novak|P] was born in [Brno|L] on 4 May 1961.", [("Emil Novak", "BORN_IN", "Brno"), ("Emil Novak", "BORN_ON", "1961-05-04")]),
    ("[Leila Haddad|P] was born on March 3, 1975.", [("Leila Haddad", "BORN_ON", "1975-03-03")]),
    ("[Emil Novak|P] is a member of the [Royal Genome Society|O].", [("Emil Novak", "MEMBER_OF", "Royal Genome Society")]),
    ("[Leila Haddad|P] joined the [Royal Genome Society|O] as a fellow in 2011.", [("Leila Haddad", "WORKS_FOR", "Royal Genome Society", {"role": "fellow", "from": "2011"})]),
    ("[Emil Novak|P] met [Leila Haddad|P] at a conference.", [("Emil Novak", "OTHER", "Leila Haddad")]),
    ("[Saint Brannock Hospital|O] treated [Emil Novak|P].", [("Saint Brannock Hospital", "OTHER", "Emil Novak")]),
    ("[Leila Haddad|P] spoke at [CardioConf 2023|E].", [("Leila Haddad", "PARTICIPATED_IN", "CardioConf 2023")]),
    ("[Emil Novak|P] and [Jun Aoki|P] took part in the [Aurora Trial|J].", [("Emil Novak", "PARTICIPATED_IN", "Aurora Trial"), ("Jun Aoki", "PARTICIPATED_IN", "Aurora Trial")]),
    ("[CardioConf 2023|E] was held in [Vienna|L].", [("CardioConf 2023", "LOCATED_IN", "Vienna")]),
    ("[GeneSummit|E] took place in [Montreal|L] in 2022.", [("GeneSummit", "LOCATED_IN", "Montreal", {"from": "2022", "to": "2022"})]),
    ("Patients at [Saint Brannock Hospital|O] praised [Leila Haddad|P].", []),
    ("According to [Emil Novak|P], funding for the [Aurora Trial|J] is uncertain.", []),
    # --- public sector / geography / culture ---
    ("[Porto Library|O] is based in [Porto|L].", [("Porto Library", "HEADQUARTERED_IN", "Porto")]),
    ("The headquarters of [Nordic Rail|O] are in [Bergen|L].", [("Nordic Rail", "HEADQUARTERED_IN", "Bergen")]),
    ("[Bergen|L] is a city in [Norway|L].", [("Bergen", "LOCATED_IN", "Norway")]),
    ("[Alfama|L] is part of [Lisbon|L].", [("Alfama", "PART_OF", "Lisbon")]),
    ("[Nordic Rail|O] is owned by [Calder Group|O].", [("Nordic Rail", "SUBSIDIARY_OF", "Calder Group")]),
    ("[Calder Group|O] owns [Porto Press|O].", [("Porto Press", "SUBSIDIARY_OF", "Calder Group")]),
    ("[Porto Press|O] published [Salt Roads|W].", [("Porto Press", "AUTHORED", "Salt Roads")]),
    ("[Rita Campos|P], the author of [Salt Roads|W], lives in [Porto|L].", [("Rita Campos", "AUTHORED", "Salt Roads"), ("Rita Campos", "OTHER", "Porto")]),
    ("[Nordic Rail|O] has offices in [Oslo|L] and [Malmo|L].", [("Nordic Rail", "LOCATED_IN", "Oslo"), ("Nordic Rail", "LOCATED_IN", "Malmo")]),
    ("[Lisbon|L]-based [Porto Press|O] hired [Rita Campos|P] as an editor.", [("Porto Press", "HEADQUARTERED_IN", "Lisbon"), ("Rita Campos", "WORKS_FOR", "Porto Press", {"role": "editor"})]),
    ("[Norway|L] and [Portugal|L] signed the treaty in [Vienna|L].", []),
    ("Trains leave [Bergen|L] every hour and reach [Oslo|L] by noon.", []),
    ("[Nordic Rail|O] is a member of the [European Transit Union|O].", [("Nordic Rail", "MEMBER_OF", "European Transit Union")]),
    ("[Nordic Rail|O] belongs to the [European Transit Union|O].", [("Nordic Rail", "MEMBER_OF", "European Transit Union")]),
    # --- cross-sentence and multi-clause ---
    ("[Helios Energy|O] grew quickly. The company is headquartered in [Tallinn|L].", [("Helios Energy", "HEADQUARTERED_IN", "Tallinn")]),
    ("[Ana Duarte|P] studied physics. She founded [Lumen Labs|O] in 2012.", [("Ana Duarte", "FOUNDED", "Lumen Labs", {"from": "2012"}), ("Lumen Labs", "FOUNDED_ON", "2012")]),
    ("[Helios Energy|O] sued [Calder Group|O]. The company uses [Kafka|T].", [("Helios Energy", "OTHER", "Calder Group")]),
    ("[Ana Duarte|P] called [Sara Lindqvist|P]. She founded [Kestrel Robotics|O].", [("Ana Duarte", "OTHER", "Sara Lindqvist")]),
    ("[Ana Duarte|P] founded [Lumen Labs|O] and leads [Project Heron|J].", [("Ana Duarte", "FOUNDED", "Lumen Labs"), ("Ana Duarte", "LEADS", "Project Heron")]),
    ("[Jun Aoki|P], who works for [Kestrel Robotics|O], wrote [Field Notes|W].", [("Jun Aoki", "WORKS_FOR", "Kestrel Robotics"), ("Jun Aoki", "AUTHORED", "Field Notes")]),
    ("After leaving [Calder Group|O] in 2019, [Ines Moreau|P] joined [Nordic Rail|O].", [("Ines Moreau", "WORKS_FOR", "Calder Group", {"to": "2019"}), ("Ines Moreau", "WORKS_FOR", "Nordic Rail")]),
    ("[Ines Moreau|P] left [Nordic Rail|O] in June 2022 to write a book.", [("Ines Moreau", "WORKS_FOR", "Nordic Rail", {"to": "2022-06"})]),
    ("[Otto Brandt|P], former CEO of [Brightwater Foods|O], advises [Porto Press|O].", [("Brightwater Foods", "HAS_CEO", "Otto Brandt"), ("Otto Brandt", "OTHER", "Porto Press")]),
    ("Former [Calder Group|O] CEO [Ines Moreau|P] resigned.", [("Calder Group", "HAS_CEO", "Ines Moreau")]),
    ("[Helios Energy|O] uses [Kafka|T], not [RabbitMQ|T].", [("Helios Energy", "USES", "Kafka"), ("Helios Energy", "USES", "RabbitMQ", {"neg": True})]),
    ("Neither [Atlas|D] nor [Beacon|D] uses [Cassandra|T].", [("Atlas", "USES", "Cassandra", {"neg": True}), ("Beacon", "USES", "Cassandra", {"neg": True})]),
    ("[Helios Energy|O] denied that it had acquired [Norvik Solar|O].", []),
    ("It is not true that [Lumen Labs|O] acquired [Kestrel Robotics|O].", []),
    ("[Tern Logistics|O] appointed [Piotr Zielak|P] chief technology officer in 2023.", [("Piotr Zielak", "WORKS_FOR", "Tern Logistics", {"role": "chief technology officer", "from": "2023"})]),
    ("[Sara Lindqvist|P] was named CEO of [Kestrel Robotics|O] in January 2020.", [("Kestrel Robotics", "HAS_CEO", "Sara Lindqvist", {"from": "2020-01"})]),
    ("Company: [Helios Energy|O] | CEO: [Mira Okafor|P] | Headquarters: [Tallinn|L] | Founded: 2009", [("Helios Energy", "HAS_CEO", "Mira Okafor"), ("Helios Energy", "HEADQUARTERED_IN", "Tallinn"), ("Helios Energy", "FOUNDED_ON", "2009")]),
    ("Product: [Atlas|D] | Vendor: [Lumen Labs|O] | Depends on: [OpenSSL|T], [Redis|T]", [("Lumen Labs", "DEVELOPS", "Atlas"), ("Atlas", "DEPENDS_ON", "OpenSSL"), ("Atlas", "DEPENDS_ON", "Redis")]),
]  # fmt: skip


def unmark(marked: str) -> tuple[str, list[tuple[str, str, int, int]]]:
    """Return plain text and (name, type, start, end) for each marked entity."""
    text, entities, pos = "", [], 0
    for m in re.finditer(r"\[([^\]|]+)\|(\w)\]", marked):
        text += marked[pos : m.start()]
        entities.append((m[1], TYPES[m[2]], len(text), len(text) + len(m[1])))
        text += m[1]
        pos = m.end()
    return text + marked[pos:], entities
