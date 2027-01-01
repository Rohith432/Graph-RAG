| Documents | 24 | 250 | 1000 |
|---|---|---|---|
| Passages / entities / relationships | 120 / 175 / 84 | 296 / 1843 / 267 | 1145 / 6346 / 999 |
| Full index, s | 6.11 | 23.33 | 236.0 |
| Documents per second | 3.93 | 10.71 | 4.24 |
| Slowest stages, s | entities 2.0, embed 1.8, parse 1.5 | graph 10.0, entities 5.8, embed 3.3 | graph 174.1, entities 26.1, other 15.1 |
| Full index from cache, s | 0.77 | 15.04 | 185.87 |
| Graph rebuild, ms | 12.3 | 79.7 | 365.6 |
| Update one document, ms | 60 | 160 | 400 |
| First question after a change, ms | 28.1 | 57.1 | 313.4 |
| Peak memory, MB | 600 | 590 | 661 |
| Database / cache, MB | 1.09 / 0.65 | 3.49 / 1.76 | 12.49 / 6.65 |

Question time in ms, p50 / p95:

| Mode | 24 cold | 24 warm | 250 cold | 250 warm | 1000 cold | 1000 warm |
|---|---|---|---|---|---|---|
| auto | 21.0 / 42.7 | 0.6 / 0.9 | 20.2 / 42.9 | 0.6 / 0.9 | 32.3 / 73.5 | 0.7 / 0.8 |
| local | 20.2 / 31.1 | 0.6 / 0.7 | 20.0 / 35.5 | 0.6 / 0.9 | 30.1 / 53.5 | 0.6 / 0.7 |
| global | 16.2 / 23.9 | 0.6 / 1.0 | 19.7 / 27.9 | 0.6 / 0.8 | 34.5 / 64.2 | 0.6 / 0.8 |
| multi_hop | 26.2 / 36.0 | 0.7 / 1.0 | 20.4 / 42.5 | 0.6 / 0.8 | 31.8 / 69.2 | 0.6 / 0.9 |
| hybrid | 10.1 / 14.0 | 0.5 / 0.6 | 11.1 / 13.8 | 0.5 / 0.7 | 12.6 / 20.6 | 0.5 / 0.6 |
| vector | 9.2 / 12.9 | 0.5 / 0.6 | 10.1 / 12.3 | 0.5 / 0.6 | 10.2 / 19.0 | 0.5 / 0.6 |
| keyword | 7.3 / 10.1 | 0.5 / 0.6 | 8.6 / 10.6 | 0.5 / 0.6 | 8.9 / 18.5 | 0.5 / 0.6 |
