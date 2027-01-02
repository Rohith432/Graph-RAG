# Graph schema

```mermaid
erDiagram
  DOCUMENT ||--o{ CHUNK : has
  CHUNK ||--o{ MENTION : contains
  MENTION }o--|| ENTITY : "refers to"
  ENTITY ||--o{ ASSERTION : subject
  ENTITY |o--o{ ASSERTION : object
  ASSERTION ||--|{ EVIDENCE : "supported by"
  CHUNK ||--o{ EVIDENCE : quotes
  ENTITY }o--o{ ENTITY : "possible same as"
  COMMUNITY }o--o{ ENTITY : groups
```

A relationship is an **assertion**: subject, relation, object (an entity or a date), polarity, optional role and validity
dates, and at least one **evidence** row holding the exact quote and its position. Support counts distinct documents, so
repeating a claim inside one file adds nothing.

**Status.** `active`; `disputed` when single-valued facts disagree; `superseded` when the text itself dates the change.

**Entity types.** PERSON, ORGANIZATION, LOCATION, PRODUCT, TECHNOLOGY, PROJECT, EVENT, WORK, CONCEPT.

**Relations** (F = one value at a time, IF = one source per target, S = symmetric)

| Relation | Direction | Rule |
|---|---|---|
| WORKS_FOR | PERSON -> ORGANIZATION | - |
| LEADS | PERSON -> EVENT, ORGANIZATION, PRODUCT, PROJECT, TECHNOLOGY | - |
| HAS_CEO | ORGANIZATION -> PERSON | F |
| FOUNDED | ORGANIZATION, PERSON -> ORGANIZATION, PRODUCT, PROJECT, TECHNOLOGY | - |
| MEMBER_OF | ORGANIZATION, PERSON -> ORGANIZATION | - |
| BORN_IN | PERSON -> LOCATION | F |
| HEADQUARTERED_IN | ORGANIZATION -> LOCATION | F |
| LOCATED_IN | any except PERSON -> LOCATION | - |
| PART_OF | any except PERSON -> any except PERSON | - |
| SUBSIDIARY_OF | ORGANIZATION -> ORGANIZATION | F |
| ACQUIRED | ORGANIZATION -> ORGANIZATION, PRODUCT, PROJECT, TECHNOLOGY | IF |
| DEVELOPS | ORGANIZATION, PERSON -> CONCEPT, PRODUCT, PROJECT, TECHNOLOGY | - |
| USES | any except LOCATION -> CONCEPT, PRODUCT, PROJECT, TECHNOLOGY | - |
| DEPENDS_ON | CONCEPT, PRODUCT, PROJECT, TECHNOLOGY -> CONCEPT, PRODUCT, PROJECT, TECHNOLOGY | - |
| AUTHORED | ORGANIZATION, PERSON -> WORK | - |
| PARTICIPATED_IN | ORGANIZATION, PERSON -> EVENT, PROJECT | - |
| PARTNERS_WITH | ORGANIZATION -> ORGANIZATION | S |
| COMPETES_WITH | ORGANIZATION, PRODUCT, PROJECT, TECHNOLOGY -> ORGANIZATION, PRODUCT, PROJECT, TECHNOLOGY | S |
| SUCCEEDED_BY | any -> any | F IF |
| FOUNDED_ON | ORGANIZATION, PRODUCT, PROJECT, TECHNOLOGY -> date | F |
| BORN_ON | PERSON -> date | F |
| OTHER | any -> any | - |

Tables: [docs/DATA_SCHEMA.md](docs/DATA_SCHEMA.md). Defined in `backend/graphrag/ontology.py`; changing it requires bumping `VERSION`.
