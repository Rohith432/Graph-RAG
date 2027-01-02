"""A small invented corpus in other domains (an observatory, a football club, a cheese cooperative, a court) with list and count
questions. Written after the list code was frozen; `FIRST_RUN_WRONG` records what the first run got wrong and is not a target."""

DOCUMENTS = {
    "observatory.md": """# Mount Serrat Observatory

Mount Serrat Observatory stands above the town of Alvera and is operated by the University of Alvera. Its director is Petra Nowak.

## Instruments

The observatory has three telescopes: the Halley Reflector, the Dawn Array and the Small Solar Telescope. The Halley Reflector was built by Zenith Optics in 1998. The Dawn Array was built by Korda Instruments and uses the Pulsar Pipeline software.

## Visiting astronomers in 2024

- Ingmar Falk, from the University of Lund
- Chiara Bassi, from the Turin Institute of Physics
- Yuki Tanabe, from the University of Kyoto

## Discoveries

Petra Nowak and Ingmar Falk discovered the comet Nowak-Falk in 2022. The Dawn Array found two new pulsars in 2023.
""",
    "transfers.csv": """Player,Position,From,To,Season,Fee
Marek Dolan,goalkeeper,Redbridge Town,Harwick City,2022,1.2 million
Sami Okoro,striker,Harwick City,Port Lorne,2022,3.5 million
Luis Ferrer,midfielder,Port Lorne,Harwick City,2023,2.0 million
Jonah Pike,defender,Harwick City,Redbridge Town,2024,free
Emil Sand,striker,Kelso Rovers,Harwick City,2024,4.1 million
""",
    "club.md": """# Harwick City Football Club

Harwick City plays its home games at Millfield Stadium. The club is owned by Brenner Holdings, which also owns the radio station Harwick FM and the brewery Old Lantern.

The first team is coached by Alba Ruiz. Her assistants are Tom Gale and Priti Shah. Former managers of the club include Derek Moss, Ian Calloway and Sofia Brandt.

Harwick City won the Northern Cup in 1987, 2005 and 2019.
""",
    "cooperative.md": """# Annual report of the Varra Valley Cheese Cooperative

The cooperative was founded in 1961 by five farms. Today it has 23 member farms and employs 48 people.

## Cheeses

| Cheese | Milk | Aged (months) | Dairy |
| --- | --- | --- | --- |
| Varra Blue | cow | 4 | Upper Mill |
| Old Shepherd | sheep | 12 | Ridge Dairy |
| Tolmin Soft | goat | 1 | Ridge Dairy |
| Winter Wheel | cow | 18 | Upper Mill |
| Little Varra | cow | 2 | Ridge Dairy |

## Exports

The cooperative sells its cheese to shops in Austria, Denmark and Japan. Sales to Norway ended in 2020.

## Awards

Winter Wheel won a gold medal in Lyon in 2023. Old Shepherd won silver in the same year.
""",
}

# (question, items that the answer has to hold and no others; a number for a count; None when nothing can be listed)
QUESTIONS = [
    ("Which telescopes does Mount Serrat Observatory have?", ["Halley Reflector", "Dawn Array", "Small Solar Telescope"]),
    ("Who were the visiting astronomers at Mount Serrat Observatory in 2024?", ["Ingmar Falk", "Chiara Bassi", "Yuki Tanabe"]),
    ("Who discovered the comet Nowak-Falk?", ["Petra Nowak", "Ingmar Falk"]),
    ("How many telescopes does the Mount Serrat Observatory have?", 3),
    ("Which players moved to Harwick City?", ["Marek Dolan", "Luis Ferrer", "Emil Sand"]),
    ("Which strikers are in the transfers list?", ["Sami Okoro", "Emil Sand"]),
    ("How many players were transferred in 2022?", 2),
    ("Which companies does Brenner Holdings own?", ["Harwick City", "Harwick FM", "Old Lantern"]),
    ("Who are the former managers of Harwick City?", ["Derek Moss", "Ian Calloway", "Sofia Brandt"]),
    ("Which cheeses are made from cow milk?", ["Varra Blue", "Winter Wheel", "Little Varra"]),
    ("How many cheeses does Ridge Dairy make?", 3),
    ("To which countries does the Varra Valley Cheese Cooperative sell its cheese?", ["Austria", "Denmark", "Japan"]),
    ("How many member farms does the Varra Valley Cheese Cooperative have?", 23),
    ("Which cheeses won a medal in 2023?", ["Winter Wheel", "Old Shepherd"]),
    ("Which telescopes does the University of Kyoto operate?", None),
]

# First run, code untouched since: 9 of 15 right, 20 of 27 items, no wrong item.
FIRST_RUN_WRONG = {
    "Which players moved to Harwick City?",
    "Which strikers are in the transfers list?",
    "Which companies does Brenner Holdings own?",
    "How many cheeses does Ridge Dairy make?",
    "How many member farms does the Varra Valley Cheese Cooperative have?",
    "Which cheeses won a medal in 2023?",
}
