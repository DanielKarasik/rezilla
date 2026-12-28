# Recognition batch test report

Date: 2026-12-27

The 40 generated fixtures were preprocessed locally with the app’s Apple Vision foreground crop and OCR, then tested against live eBay image search. They cover 18 clear product views, 18 difficult views, three empty-scene/person controls, and one held-shoe control. The fixture photos have no readable labels; separate real fragrance photos test label-visible and label-hidden behavior.

| Test pass | Clear | Difficult | Empty controls |
|---|---:|---:|---:|
| eBay visual search without Vision class hints | 10/18 | 6/18 | 3/3 no false item |
| Strong Apple Vision hints corroborated by eBay | 7/7 | 6/7 | 3/3 no false item |

The class-hint subset was selected where Apple Vision produced a specific, reasonably confident label. It yielded category-only estimates, always marked low confidence. The difficult hanging-helmet case remained unmatched. A held shoe was classified as a low-confidence sneaker; the three truly empty/person-only controls stayed unmatched.

## Real user photos

- Visible fragrance text (`IMG_4453.HEIC`): OCR recovered “Ibiza” and “Sunset Cafe”; eBay matched Ramon Monegal Ibiza Sunset Cafe in 6 active listings (about 0.75–1.1 seconds).
- Hidden fragrance label (`IMG_4454.HEIC`): no solid match. Image results were mostly unrelated blue vintage bottles, jars, and shakers, so valuation was withheld.
- Shaker (`IMG_4456.HEIC`): low-confidence “shaker” category estimate from 17 listings.

## What changed after the batch

Image-only title consensus can suggest a brand from a generic-looking shape. Those results now always display as low-confidence visual estimates. The phone also sends Apple Vision’s broad class labels; the backend uses them only when eBay titles or categories corroborate the class. Text/GTIN matches retain the stronger identity tier.

## Per-fixture raw eBay results

| ID | View | Expected | Result before on-device class corroboration |
|---|---|---|---|
| R01 | clear | phone, smartphone, mobile phone | samsung galaxy |
| R02 | difficult | phone, smartphone, mobile phone | No solid match |
| R03 | clear | laptop, notebook computer | macbook apple |
| R04 | difficult | laptop, notebook computer | No solid match |
| R05 | clear | earbud, headphone | apple airpods |
| R06 | difficult | earbud, headphone | No solid match |
| R07 | clear | camera | camera |
| R08 | difficult | camera | camera |
| R09 | clear | jeans, pants, trousers | No solid match |
| R10 | difficult | jeans, pants, trousers, clothing | No solid match |
| R11 | clear | sneaker, shoe, footwear | asics running |
| R12 | difficult | sneaker, shoe, footwear | asics running |
| R13 | clear | perfume, fragrance, bottle | No solid match |
| R14 | difficult | perfume, fragrance, bottle | No solid match |
| R15 | clear | vacuum, cleaner | vacuum cordless |
| R16 | difficult | vacuum, cleaner | dyson vacuum handheld |
| R17 | clear | blender | No solid match |
| R18 | difficult | blender | No solid match |
| R19 | clear | chair | chair |
| R20 | difficult | chair | chair |
| R21 | clear | book | No solid match |
| R22 | difficult | book | No solid match |
| R23 | clear | toy, vehicle, car | No solid match |
| R24 | difficult | toy, vehicle, car | No solid match |
| R25 | clear | figurine, statue, collectible | pepper salt ceramic |
| R26 | difficult | figurine, statue, collectible | No solid match |
| R27 | clear | drill, power tool | No solid match |
| R28 | difficult | drill, power tool | No solid match |
| R29 | clear | helmet | No solid match |
| R30 | difficult | helmet | No solid match |
| R31 | clear | headlight, vehicle part, automotive part | No solid match |
| R32 | difficult | headlight, vehicle part, automotive part | No solid match |
| R33 | clear | watch, wristwatch | watch |
| R34 | difficult | watch, wristwatch | watch |
| R35 | clear | mug, cup | mug |
| R36 | difficult | mug, cup | mug |
| N01 | negative | person, body_part, scene, unknown | No solid match |
| N02 | held item | sneaker, shoe, footwear | asics running contend |
| N03 | negative | scene, unknown | No solid match |
| N04 | negative | body_part, person, unknown | No solid match |

The generated set is synthetic, so these numbers are directional. It is useful for catching category and false-positive behavior, but it does not establish accuracy on the full range of real used goods.
