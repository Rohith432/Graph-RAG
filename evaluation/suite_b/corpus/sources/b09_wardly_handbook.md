# Wardly: handbook for the people who have to run it

Wardly tells a hospital which beds are free, which are about to be, and which only look free because somebody has gone for a walk. Ottermole Systems writes it and looks after it. This page is for your technical staff; the one for nurses is shorter and has pictures.

## Before you install

You will need:

- a **Pebble** server, version 4 or newer. Wardly keeps everything in it and will refuse to start without one
- a machine for each ward with a screen that can be wiped
- somebody who knows where the fuse box is

Pebble is not ours. It comes from the computing department of the University of Wexcombe, costs nothing, and is released under the Common Meadow licence. Wardly itself is not free and the source is not public.

```
wardly setup --pebble db.example:5050 --wards wards.csv
```

## The pieces

| Piece | What it does |
| --- | --- |
| Porter | Moves patients between wards on the screen, and with luck in life |
| Tannoy | Sends alerts to pagers. Can be switched off for the night |
| Almanac | Guesses tomorrow's admissions from the last three winters |

Almanac is the only piece that is optional. It does not look at the names of patients.

## Where it is running

Since 2023 Wardly has been in daily use at both hospitals of the Wexcombe trust, St Osyth's and the Lindle Infirmary. We talked to the Northmere Ambulance Service as well, who in the end went for Nightboard, the product of our old sparring partners Hobnail Software. No hard feelings. Nightboard is good at ambulances.

## Cousins

Berthline does for ships what Wardly does for beds, and the two share a scheduling engine called Cribbage that we wrote in 2017. Berthline also needs Pebble. Stubb, our box-office program, is older than either. It has no Cribbage in it and keeps its data in plain files, so please do not point it at your Pebble server.

## Who to shout at

Xiomara Teague has been in charge of Wardly since March 2025. Barnaby Quist, who ran it before her, now looks after Berthline. Leocadia Finch started the company in 2009 in her mother's kitchen, is still its chief executive, and still answers the telephone if you ring before eight.

Our address changed in October 2025. We are now in the old tram depot in Tarrowby. Anything sent to Hexworth will be read by a dentist.

## Odds and ends

**Can it run without a network?** For about six hours, from a local copy. This has been tested in earnest.

**Is it a medical device?** No, and please do not plug anybody into it.

**Will there be a version for vets?** People ask. There are no plans.
