# Loomgrid

Loomgrid is a power-flow simulator for people who have to answer questions about real grids before lunch. It is developed at [Fennimore Labs](https://fennimore.example) and released under the MIT licence.

```
pip install loomgrid
loomgrid run examples/brannick.toml --hours 72
```

## Requirements

- Python 3.11 or newer
- A running **SpindleDB** server, version 5 or later. There is an in-memory mode for the tests, but it will lose your results and we will not be sympathetic.
- **Gridwords** for substation names. It is installed for you.

Loomgrid used to need a commercial solver. Since version 3.0 it does not; the built-in `weft` solver handles everything we have thrown at it. If a tutorial tells you to buy a licence key, the tutorial is out of date.

## Who uses it

The Northlight Grid Authority ran its Brannick substation study on Loomgrid in 2023. CVIES teaches with it. Dispatch software for the Ironleaf racks at Brannick began life as a fork of our scheduler, and we maintain that too.

If you work at Corvane Hydro and are reading this: we heard you built your own. Good for you. We would still like to see the test cases.

## Maintainers

Jonas Achterberg (lead) and Wren Halloran. Sofia Reyes-Hart started the project in 2018, back when it was a spreadsheet with ambitions, and now mostly runs the company. She is the chief executive, so please do not send her pull requests.

## Relationship to the Open Grid Foundation

The OGF hosts our mailing list. It does not own Loomgrid and has no say in the roadmap. Fennimore Labs is a member of the foundation like anyone else.

## Changelog, abridged

| Version | Date | What changed |
| --- | --- | --- |
| 4.1 | 2024-03-02 | Native reader for Harrow forecast files |
| 4.0 | 2023-06-19 | Gridwords is now mandatory |
| 3.0 | 2021-10-05 | Commercial solver dropped |

## Not to be confused with

Kelpie, the turbine controller. Same company, same coffee machine, different team, no shared code. Issues about turbines opened here will be closed with a polite note.
