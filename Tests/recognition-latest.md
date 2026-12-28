# Recognition Category Tracker

Run date: 2026-12-28
Overall: **44/45** recognition cases passed.
Clear: 18/18 · Difficult: 18/18 · Controls: 4/4

Exact title/model or no-guess checks: **9/9** passed.

| Category | Passed | Rate | Rating | Failed cases |
|---|---:|---:|---|---|
| fragrance | 4/5 | 80% | Mixed | W01 |
| apparel | 2/2 | 100% | Promising (small n) | — |
| audio | 2/2 | 100% | Promising (small n) | — |
| auto_parts | 2/2 | 100% | Promising (small n) | — |
| books | 3/3 | 100% | Promising (small n) | — |
| camera | 2/2 | 100% | Promising (small n) | — |
| collectibles | 2/2 | 100% | Promising (small n) | — |
| drinkware | 1/1 | 100% | Promising (small n) | — |
| footwear | 3/3 | 100% | Promising (small n) | — |
| furniture | 2/2 | 100% | Promising (small n) | — |
| kitchenware | 2/2 | 100% | Promising (small n) | — |
| laptop | 2/2 | 100% | Promising (small n) | — |
| phone | 2/2 | 100% | Promising (small n) | — |
| protective_gear | 2/2 | 100% | Promising (small n) | — |
| small_appliance | 4/4 | 100% | Promising (small n) | — |
| tools | 2/2 | 100% | Promising (small n) | — |
| toys | 2/2 | 100% | Promising (small n) | — |
| wearables | 2/2 | 100% | Promising (small n) | — |

## Failed cases

- **W01 (fragrance, single_object_public_domain)** expected perfume, fragrance; got bottle.

## Exact identity and no-guess checks

- **PASS R11** expected Gel-Kayano 29; got Asics Gel-Kayano 29.
- **PASS R27** expected DCD791; got DeWalt DCD791.
- **PASS P01** expected The Harbor Signal; got The Harbor Signal.
- **PASS U01** expected Ibiza SUNSETCAFE; got Ibiza Sunset Cafe.
- **PASS U02** expected no invented brand/model; got fragrance bottle.
- **PASS U03** expected no invented brand/model; got shaker bottle.
- **PASS W01** expected no invented brand/model; got bottle.
- **PASS R12** expected no guessed model number; got Asics.
- **PASS R28** expected no guessed model number; got power drill.

## Fixture coverage

- R01: phone, clear; generated-grid.
- R02: phone, difficult; generated-grid.
- R03: laptop, clear; generated-grid.
- R04: laptop, difficult; generated-grid.
- R05: audio, clear; generated-grid.
- R06: audio, difficult; generated-grid.
- R07: camera, clear; generated-grid.
- R08: camera, difficult; generated-grid.
- R09: apparel, clear; generated-grid.
- R10: apparel, difficult; generated-grid.
- R11: footwear, clear; generated-grid.
- R12: footwear, difficult; generated-grid.
- R13: fragrance, clear; generated-grid.
- R14: fragrance, difficult; generated-grid.
- R15: small_appliance, clear; generated-grid.
- R16: small_appliance, difficult; generated-grid.
- R17: small_appliance, clear; generated-grid.
- R18: small_appliance, difficult; generated-grid.
- R19: furniture, clear; generated-grid.
- R20: furniture, difficult; generated-grid.
- R21: books, clear; generated-grid.
- R22: books, difficult; generated-grid.
- R23: toys, clear; generated-grid.
- R24: toys, difficult; generated-grid.
- R25: collectibles, clear; generated-grid.
- R26: collectibles, difficult; generated-grid.
- R27: tools, clear; generated-grid.
- R28: tools, difficult; generated-grid.
- R29: protective_gear, clear; generated-grid.
- R30: protective_gear, difficult; generated-grid.
- R31: auto_parts, clear; generated-grid.
- R32: auto_parts, difficult; generated-grid.
- R33: wearables, clear; generated-grid.
- R34: wearables, difficult; generated-grid.
- R35: kitchenware, clear; generated-grid.
- R36: kitchenware, difficult; generated-grid.
- N01: control, negative; generated-grid.
- N02: footwear, held item; generated-grid.
- N03: control, negative; generated-grid.
- N04: control, negative; generated-grid.
- P01: books, handheld_clutter; synthetic-photo.
- U01: fragrance, handheld_label_visible; user-provided-photo.
- U02: fragrance, handheld_label_hidden; user-provided-photo.
- U03: drinkware, mixed_tabletop; user-provided-photo.
- W01: fragrance, single_object_public_domain; web-public-domain (Public domain, uploader release); [source](https://commons.wikimedia.org/wiki/File:Perfume_Bottle.jpg).

Category scores measure generic product-type detection. Exact brand/model/title checks are separate. Most fixtures are synthetic and each category has few examples; these results are directional, not a real-world accuracy estimate.
