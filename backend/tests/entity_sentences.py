"""Hand-written entity gold. [[name|TYPE]] marks an entity; ALIASES lists (sentence index, name, alias).

Written before the rules. DEV was used to develop them; HELD_OUT was scored only as an aggregate and
its errors were not inspected during development. Same author as the rules, so treat scores as optimistic.
"""

DEV = [
    # business
    "[[Marlowe Foods|ORGANIZATION]] appointed [[Dana Whitfield|PERSON]] as chief financial officer, replacing [[Luis Ortega|PERSON]].",
    "[[Brightwell Inc.|ORGANIZATION]] acquired the logistics firm [[Cargonaut|ORGANIZATION]] for $40 million in March 2021.",
    "Headquartered in [[Rotterdam|LOCATION]], [[Veldt Shipping|ORGANIZATION]] competes with [[Maersk|ORGANIZATION]] on routes to [[Brazil|LOCATION]].",
    "[[International Grain Council|ORGANIZATION]] ([[IGC|ORGANIZATION]]) members met in [[Geneva|LOCATION]] on Tuesday.",
    "[[Solara Energy|ORGANIZATION]], formerly known as [[Helio Partners|ORGANIZATION]], sells the [[SunBrick|PRODUCT]] battery.",
    "CEO [[Amara Nwosu|PERSON]] said [[Tidewater Bank|ORGANIZATION]]'s revenue rose 12% in the third quarter.",
    "The [[Payments team|ORGANIZATION]] at [[Norwick|ORGANIZATION]] reports to [[Priya Raman|PERSON]], vice president of engineering.",
    # software
    "[[Project Lantern|PROJECT]] migrates the billing service from [[Oracle Database|TECHNOLOGY]] to [[PostgreSQL|TECHNOLOGY]].",
    "The [[Quarry|PRODUCT]] platform depends on [[Kafka|TECHNOLOGY]], [[Redis|TECHNOLOGY]] and the [[OpenSearch|TECHNOLOGY]] engine.",
    "[[Elena Fischer|PERSON]] wrote the scheduler in [[Rust|TECHNOLOGY]], and it speaks the [[gRPC|TECHNOLOGY]] protocol.",
    "We deployed [[Beacon|PRODUCT]] 2.3, a monitoring tool that [[Hollis Labs|ORGANIZATION]] maintains on [[Kubernetes|TECHNOLOGY]].",
    "The [[Nimbus|PROJECT]] project was led by [[Tomasz Zielinski|PERSON]] and replaced an older [[MySQL|TECHNOLOGY]] database.",
    "[[DataForge|PRODUCT]] uses [[GraphQL|TECHNOLOGY]]; its dashboard is built with [[React|TECHNOLOGY]].",
    "Customers access [[Kestrel Cloud|PRODUCT]] through a [[REST|TECHNOLOGY]] API written in [[Python|TECHNOLOGY]].",
    "[[Simple Object Access Protocol|TECHNOLOGY]] ([[SOAP|TECHNOLOGY]]) was widely used before JSON services.".replace(
        "JSON", "[[JSON|TECHNOLOGY]]"
    ),
    # science
    "[[Marie Curie|PERSON]] was born in [[Warsaw|LOCATION]] and worked at the [[University of Paris|ORGANIZATION]].",
    "The [[Hubble Space Telescope|PRODUCT]] was launched by [[NASA|ORGANIZATION]] in 1990.",
    "Researchers at the [[Max Planck Institute|ORGANIZATION]] in [[Heidelberg|LOCATION]] presented the results at the [[Neural Computation Conference|EVENT]].",
    '[[Rosalind Achterberg|PERSON]]\'s paper "[[Patterns of Coastal Erosion|WORK]]" describes sediment transport along the [[North Sea|LOCATION]].',
    "[[CRISPR|TECHNOLOGY]] was adapted for gene editing by [[Jennifer Doudna|PERSON]] and [[Emmanuelle Charpentier|PERSON]].",
    "The [[Tern Island Observatory|ORGANIZATION]] studies [[General Relativity|CONCEPT]] with pulsar timing.",
    # history
    "[[Charles Darwin|PERSON]] published [[On the Origin of Species|WORK]] in 1859.",
    "The [[Battle of Hastings|EVENT]] was fought in 1066 between [[William of Normandy|PERSON]] and [[Harold Godwinson|PERSON]].",
    "[[Istanbul|LOCATION]], previously known as [[Constantinople|LOCATION]], was the capital of the [[Ottoman Empire|LOCATION]].",
    "The [[Treaty of Utrecht|WORK]] ended the [[War of the Spanish Succession|EVENT]].",
    "During [[World War II|EVENT]], [[Alan Turing|PERSON]] worked at [[Bletchley Park|LOCATION]].",
    # public administration
    "The [[Ministry of Transport|ORGANIZATION]] approved the [[Harbour Tunnel|LOCATION]] and consulted the [[City of Lisbon|ORGANIZATION]].",
    "Mayor [[Greta Lindqvist|PERSON]] opened the [[Clean Water Summit|EVENT]] in [[Uppsala|LOCATION]] last Friday.",
    "The [[European Commission|ORGANIZATION]] fined the company under the [[Digital Markets Act|WORK]].",
    "[[Department of Public Works|ORGANIZATION]] ([[DPW|ORGANIZATION]]) contractors use the [[PermitTrack|PRODUCT]] system for street repairs.",
    # tables
    "Project: [[Blue Heron|PROJECT]]\nOwner: [[Samuel Adeyemi|PERSON]]\nDatabase: [[Cassandra|TECHNOLOGY]]\nStatus: Active\nDue: 2024-05-01",
    "Company: [[Orrin Textiles|ORGANIZATION]]; CEO: [[Mei Tanaka|PERSON]]; Headquarters: [[Osaka|LOCATION]]; Employees: 420",
    "Overview\nThe team meets every Monday. It reviews open tickets, and nobody is assigned more than five.",
]

HELD_OUT = [
    # business
    "[[Pinecrest Holdings|ORGANIZATION]] named [[Jonah Baptiste|PERSON]] its chief operating officer after [[Carla Venn|PERSON]] resigned.",
    "In 2018, [[Fenwick & Shaw LLP|ORGANIZATION]] opened an office in [[Singapore|LOCATION]].",
    "[[Ostrava Steel|ORGANIZATION]] bought the startup [[Ferrolytic|ORGANIZATION]] and moved its staff to [[Ohio|LOCATION]].",
    "[[Global Battery Alliance|ORGANIZATION]] ([[GBA|ORGANIZATION]]) partners include [[Umicore|ORGANIZATION]] and [[Volvo|ORGANIZATION]].",
    "[[Larkspur Media|ORGANIZATION]] (formerly [[Daily Post Group|ORGANIZATION]]) is based in [[Dublin|LOCATION]].",
    "The [[Risk Analytics team|ORGANIZATION]] is managed by [[Hannah Okoro|PERSON]], who joined from [[Deloitte|ORGANIZATION]].",
    "Retailer [[Juniper & Co|ORGANIZATION]] launched the [[FreshCart|PRODUCT]] app in [[Mexico|LOCATION]].",
    # software
    "[[Project Halcyon|PROJECT]] replaces [[Jenkins|TECHNOLOGY]] with [[Argo Workflows|TECHNOLOGY]] on every cluster.",
    "The [[Mosaic|PRODUCT]] application stores sessions in the [[Redis|TECHNOLOGY]] cache and events in [[ClickHouse|TECHNOLOGY]].",
    "[[Ravi Menon|PERSON]] ported the parser from [[Java|TECHNOLOGY]] to [[Go|TECHNOLOGY]].",
    "[[Sentinel|PRODUCT]], an alerting service, was developed by [[Copperline Software|ORGANIZATION]].",
    "The [[Osprey|PROJECT]] project depends on the [[MQTT|TECHNOLOGY]] protocol and [[TensorFlow|TECHNOLOGY]].",
    "[[LedgerLite|PRODUCT]] runs on [[AWS Lambda|TECHNOLOGY]] and exports data to [[Snowflake|TECHNOLOGY]].",
    "[[Transport Layer Security|TECHNOLOGY]] ([[TLS|TECHNOLOGY]]) protects traffic between [[Nginx|TECHNOLOGY]] and the [[Django|TECHNOLOGY]] framework.",
    "[[Ingrid Solheim|PERSON]] maintains the [[Trellis|TECHNOLOGY]] library, also known as [[TrellisJS|TECHNOLOGY]].",
    # science
    "[[Niels Bohr|PERSON]] was born in [[Copenhagen|LOCATION]] and founded the [[Institute for Theoretical Physics|ORGANIZATION]].",
    "The [[James Webb Space Telescope|PRODUCT]] was built by [[Northrop Grumman|ORGANIZATION]] for [[NASA|ORGANIZATION]].",
    "A team from [[Stanford University|ORGANIZATION]] spoke at the [[Arctic Climate Symposium|EVENT]] in [[Oslo|LOCATION]].",
    '[[Kofi Mensah|PERSON]]\'s book "[[Rivers of the Sahel|WORK]]" covers the [[Niger River|LOCATION]].',
    "[[AlphaFold|TECHNOLOGY]], created by [[DeepMind|ORGANIZATION]], predicts protein structures.",
    "The [[Large Hadron Collider|PRODUCT]] at [[CERN|ORGANIZATION]] confirmed the [[Higgs boson|CONCEPT]].",
    # history
    "[[Mary Shelley|PERSON]] wrote [[Frankenstein|WORK]] while staying near [[Lake Geneva|LOCATION]].",
    "The [[Siege of Orleans|EVENT]] made [[Joan of Arc|PERSON]] famous across [[France|LOCATION]].",
    "[[Mumbai|LOCATION]], formerly known as [[Bombay|LOCATION]], grew under the [[East India Company|ORGANIZATION]].",
    "The [[French Revolution|EVENT]] began in 1789, and [[Napoleon Bonaparte|PERSON]] later ruled from [[Paris|LOCATION]].",
    "[[Ada Lovelace|PERSON]] worked with [[Charles Babbage|PERSON]] on the [[Analytical Engine|PRODUCT]].",
    # public administration
    "The [[Department of Education|ORGANIZATION]] funded [[Project Bridgeway|PROJECT]] in [[Ontario|LOCATION]].",
    "Governor [[Paul Eriksen|PERSON]] spoke at the [[National Housing Forum|EVENT]] about the [[Fair Rents Act|WORK]].",
    "[[Environmental Protection Agency|ORGANIZATION]] ([[EPA|ORGANIZATION]]) inspectors visited the [[Millbrook Dam|LOCATION]] on 4 June.",
    "The [[City Council|ORGANIZATION]] hired [[Aldgate Consulting|ORGANIZATION]] to run the [[CivicDesk|PRODUCT]] portal.",
    # tables
    "Project: [[Red Cedar|PROJECT]]\nLead: [[Yusuf Demir|PERSON]]\nFramework: [[Angular|TECHNOLOGY]]\nStatus: Delayed\nBudget: $2.1 million",
    "Event: [[Harvest Expo|EVENT]]; Organizer: [[Farmers Union|ORGANIZATION]]; City: [[Lyon|LOCATION]]; Attendance: 3,000",
    "Summary\nAll requests were closed on time. Please contact support if the printer fails again.",
]

DEV_ALIASES = [
    (3, "International Grain Council", "IGC"),
    (4, "Solara Energy", "Helio Partners"),
    (14, "Simple Object Access Protocol", "SOAP"),
    (23, "Istanbul", "Constantinople"),
    (29, "Department of Public Works", "DPW"),
]
HELD_OUT_ALIASES = [
    (3, "Global Battery Alliance", "GBA"),
    (4, "Larkspur Media", "Daily Post Group"),
    (13, "Transport Layer Security", "TLS"),
    (14, "Trellis", "TrellisJS"),
    (23, "Mumbai", "Bombay"),
    (28, "Environmental Protection Agency", "EPA"),
]
