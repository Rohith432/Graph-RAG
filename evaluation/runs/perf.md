| Documents | 24 | 250 | 1000 |
|---|---|---|---|
| Passages / entities / relationships | 120 / 175 / 84 | 296 / 1843 / 267 | 1145 / 6346 / 999 |
| Full index, s | 5.96 | 13.75 | 54.97 |
| Documents per second | 4.03 | 18.18 | 18.19 |
| Slowest stages, s | entities 2.0, embed 1.8, parse 1.5 | entities 5.4, embed 3.3, other 2.7 | entities 20.4, embed 13.5, other 11.2 |
| Full index from cache, s | 0.65 | 4.27 | 21.59 |
| Graph rebuild, ms | 11.9 | 75.8 | 312.8 |
| Update one document, ms | 60 | 110 | 320 |
| First question after a change, ms | 26.8 | 59.7 | 280.7 |
| Peak memory, MB | 601 | 591 | 657 |
| Database / cache, MB | 1.07 / 0.65 | 3.32 / 1.76 | 11.77 / 6.65 |

Question time in ms, p50 / p95:

| Mode | 24 cold | 24 warm | 250 cold | 250 warm | 1000 cold | 1000 warm |
|---|---|---|---|---|---|---|
| auto | 20.6 / 41.8 | 0.6 / 0.9 | 20.8 / 42.9 | 0.6 / 1.0 | 29.3 / 69.1 | 0.6 / 0.8 |
| local | 20.0 / 32.3 | 0.6 / 0.7 | 19.9 / 35.8 | 0.6 / 0.7 | 26.7 / 48.6 | 0.6 / 0.7 |
| global | 15.8 / 22.9 | 0.6 / 1.0 | 20.3 / 28.5 | 0.6 / 0.8 | 33.2 / 62.3 | 0.6 / 0.7 |
| multi_hop | 24.9 / 33.4 | 0.7 / 0.9 | 20.4 / 42.1 | 0.6 / 0.9 | 28.8 / 64.7 | 0.6 / 0.9 |
| hybrid | 9.7 / 13.6 | 0.5 / 0.6 | 11.2 / 13.9 | 0.5 / 0.6 | 11.7 / 19.9 | 0.5 / 0.6 |
| vector | 9.2 / 12.5 | 0.5 / 0.6 | 10.3 / 12.1 | 0.5 / 0.6 | 9.4 / 18.5 | 0.5 / 0.6 |
| keyword | 7.2 / 10.3 | 0.5 / 0.6 | 8.6 / 10.5 | 0.5 / 0.6 | 8.6 / 17.8 | 0.5 / 0.6 |
