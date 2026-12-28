import re
import unicodedata
from collections import Counter


_STOP = {
    'new', 'used', 'with', 'for', 'the', 'and', 'box', 'from', 'item', 'great',
    'condition', 'authentic', 'original', 'size', 'color', 'style', 'product',
}
_NON_COMPARABLE = re.compile(
    r'\b(?:parts only|replacement (?:lid|part|cap|piece)|for parts|broken|untested|'
    r'case only|box only|empty box|empty bottle|display only|bundle|multipack|'
    r'lot of \d+|set of \d+|\d+[- ]pack)\b', re.I
)
_COLLECTIBLE_SIGNALS = re.compile(
    r'\b(?:rare|collectible|limited edition|promo(?:tional)?|advertising|'
    r'memorabilia|prototype|signed|vintage|exclusive|anime|collab(?:oration)?)\b', re.I
)
_SMALL_SAMPLE = re.compile(r'\b(?:sample vial|sample size|sample spray|miniature|decant|travel size)\b|\b(?:[1-9]|1[0-9])\s*ml\b', re.I)
_GENERIC_VISUAL_WORDS = _STOP | {
    'book', 'bottle', 'cup', 'shoe', 'phone', 'clothing', 'apparel', 'electronics',
    'black', 'white', 'blue', 'red', 'green', 'pink', 'small', 'large', 'mens', 'womens',
    'shaker', 'tumbler', 'thermos', 'flask', 'mug', 'container', 'drinkware', 'perfume',
    'fragrance', 'cologne', 'scent', 'jacket', 'shirt', 'pants', 'dress', 'sneaker',
    'shoes', 'bag', 'purse', 'wallet', 'watch', 'headphones', 'speaker', 'charger',
    'lamp', 'chair', 'table', 'toy', 'figure', 'collectible', 'case', 'cover',
}
_VISUAL_CATEGORY_WORDS = {
    'bottle', 'shaker', 'tumbler', 'thermos', 'flask', 'mug', 'perfume', 'fragrance',
    'cologne', 'headphones', 'headset', 'speaker', 'charger', 'lamp', 'chair', 'table',
    'toy', 'figure', 'bag', 'purse', 'watch', 'phone', 'tablet', 'laptop', 'camera',
    'shoe', 'sneaker', 'jacket', 'shirt', 'dress', 'book', 'game', 'tool',
}
_VISION_CATEGORY_ALIASES = {
    'smartphone': ('smartphone', 'mobile phone', 'cell phone'),
    'laptop': ('laptop', 'notebook computer', 'macbook'),
    'camera': ('camera', 'digital camera'),
    'jeans': ('jeans', 'denim', 'trousers'),
    'sneaker': ('sneaker', 'shoes', 'footwear', 'running shoe'),
    'blender': ('blender', 'mixer'),
    'chair': ('chair', 'stool'),
    'toy vehicle': ('toy vehicle', 'vehicle toy', 'vehicle_toy', 'toy car', 'lego car'),
    'helmet': ('helmet',),
    'watch': ('watch', 'wristwatch', 'timepiece'),
    'mug': ('mug', 'cup'),
    'vacuum': ('vacuum', 'vacuum cleaner'),
}
_EBAY_CATEGORY_ALIASES = {
    'smartphone': ('cell phones & smartphones', 'mobile phones'),
    'laptop': ('laptops & netbooks', 'laptop computers'),
    'headphones': ('headphones', 'headsets', 'portable audio & headphones'),
    'camera': ('digital cameras',),
    'jeans': ('jeans',),
    'sneaker': ('athletic shoes', 'sneakers', 'shoes'),
    'fragrance': ('perfumes', 'vanity, perfume & shaving'),
    'vacuum': ('vacuums', 'vacuum cleaners'),
    'blender': ('blenders',),
    'chair': ('chairs',),
    'toy vehicle': ('toy vehicles', 'building toys', 'lego (r) building toys'),
    'figurine': ('figurines', 'statues'),
    'drill': ('power drills', 'drills'),
    'helmet': ('helmets',),
    'headlight': ('headlights',),
    'watch': ('wristwatches', 'watches'),
    'mug': ('mugs', 'cups'),
    'shaker': ('shake bottles & mixers', 'shaker bottles'),
}


def recognition_tokens(value: str) -> set[str]:
    """Keep model numbers while ignoring common listing filler words."""
    return {
        token for token in re.findall(r'[a-z0-9]+', value.lower())
        if token not in _STOP and (len(token) > 2 or any(char.isdigit() for char in token))
    }


def search_query_variants(query: str) -> list[str]:
    """Relax generic packaging words when they make marketplace search too narrow."""
    variants = [query.strip()]
    generic = {'bottle', 'container', 'packaging', 'package', 'item', 'product'}
    relaxed = [word for word in re.findall(r'[a-z0-9#-]+', query, re.I) if word.lower() not in generic]
    if len(relaxed) >= 2:
        candidate = ' '.join(relaxed)
        if candidate.casefold() not in {value.casefold() for value in variants}:
            variants.append(candidate)
    return variants


def normalize_ocr_query(text: str) -> str:
    """Drop OCR punctuation, repeated words, and near-duplicate read errors."""
    tokens = re.findall(r'[a-z0-9]+', text, re.I)
    kept: list[str] = []
    for token in tokens:
        folded = token.casefold()
        if folded in {value.casefold() for value in kept}:
            continue
        if token.isalpha() and len(token) >= 4 and any(
            value.isalpha() and len(value) >= 4 and _edit_distance_at_most_one(folded, value.casefold())
            for value in kept
        ):
            continue
        kept.append(token)
    return ' '.join(kept)


def _edit_distance_at_most_one(left: str, right: str) -> bool:
    if left == right:
        return True
    if abs(len(left) - len(right)) > 1:
        return False
    if len(left) == len(right):
        return sum(a != b for a, b in zip(left, right)) <= 1
    shorter, longer = sorted((left, right), key=len)
    index = edits = 0
    while index < len(shorter) and edits <= 1:
        if shorter[index] == longer[index + edits]:
            index += 1
        else:
            edits += 1
    return edits <= 1


def ocr_title_agreement(ocr_text: str, title: str) -> bool:
    """Fast visual-match check requiring two OCR terms to agree with a title."""
    if not ocr_text.strip() or not title.strip() or _NON_COMPARABLE.search(title):
        return False
    query_tokens = recognition_tokens(ocr_text)
    title_tokens = re.findall(r'[a-z0-9]+', title.lower())
    expanded = set(title_tokens)
    for width in (2, 3):
        expanded.update(''.join(title_tokens[index:index + width]) for index in range(len(title_tokens) - width + 1))
    if len(query_tokens & expanded) < min(2, len(query_tokens)):
        return False
    if _COLLECTIBLE_SIGNALS.search(title) or (_SMALL_SAMPLE.search(title) and not _SMALL_SAMPLE.search(ocr_text)):
        return False
    return True


def visual_consensus_query(titles: list[str]) -> str | None:
    """Find a specific product-type word repeated across many visual matches."""
    if len(titles) < 10:
        return None
    counts = Counter()
    for title in titles:
        counts.update(set(recognition_tokens(title)))
    threshold = max(8, int(len(titles) * .70 + .999))
    candidates = [word for word, count in counts.items()
                  if count >= threshold and len(word) >= 4 and word not in _GENERIC_VISUAL_WORDS]
    # One shared word often names only a broad object class (for example,
    # “shaker”). Require multiple distinctive title tokens before visual hits
    # can define an item identity or become valuation comparables.
    if len(candidates) < 2:
        return None
    candidates.sort(key=lambda word: (-counts[word], word))
    return ' '.join(candidates[:4])


def _valid_gtin(value: str) -> bool:
    digits = re.sub(r'\D', '', value)
    if len(digits) not in (8, 12, 13, 14) or not digits.isdigit():
        return False
    body, check = digits[:-1], int(digits[-1])
    total = sum(int(char) * (3 if (len(body) - index) % 2 else 1)
                for index, char in enumerate(body))
    return (10 - total % 10) % 10 == check


def verify_identity(kind: str, query: str, rows: list[dict]) -> tuple[str | None, list[str], bool]:
    """Return a supported canonical identity, accepted listing IDs and conflict state."""
    if kind not in {'gtin', 'model', 'query', 'ocr'} or not query.strip():
        return None, [], False
    if kind == 'gtin' and not _valid_gtin(query):
        return None, [], False

    code = re.search(r'(?<![A-Za-z0-9])(?:[A-Z]{1,6}[- ]?\d{2,8}[A-Z0-9]*|\d{9}[0-9Xx]|\d{13})(?![A-Za-z0-9])', query)
    terms = recognition_tokens(query)
    if kind in {'query', 'ocr'} and len(terms) < 2:
        return None, [], False
    if kind == 'model' and not code:
        return None, [], False

    accepted = []
    variant_signatures = set()
    for index, row in enumerate(rows):
        title = row.get('title', '')
        if not title or _NON_COMPARABLE.search(title) or _COLLECTIBLE_SIGNALS.search(title):
            continue
        listing_id = str(row.get('itemId') or row.get('legacyItemId') or f'{kind}-{index}-{title}')
        title_tokens = recognition_tokens(title)
        expanded = set(title_tokens)
        words = re.findall(r'[a-z0-9]+', title.casefold())
        expanded.update(''.join(words[i:i + width]) for width in (2, 3)
                        for i in range(max(0, len(words) - width + 1)))
        if kind == 'gtin':
            accepted.append((listing_id, title))
            continue
        if kind == 'model':
            normalized_code = re.sub(r'[- ]', '', code.group(0)).casefold()
            title_codes = [re.sub(r'[- ]', '', hit).casefold() for hit in re.findall(
                r'(?<![A-Za-z0-9])(?:[A-Z]{1,6}[- ]?\d{2,8}[A-Z0-9]*|\d{9}[0-9Xx]|\d{13})(?![A-Za-z0-9])', title, re.I)]
            if normalized_code not in title_codes:
                continue
        else:
            if not terms.issubset(expanded) or not comparable_listing(query, title, 'other'):
                continue
            if kind == 'ocr' and not ocr_title_agreement(query, title):
                continue
        variant = tuple(sorted(re.findall(r'\b(?:\d+\s?(?:gb|tb|ml|oz)|\d+(?:st|nd|rd|th)?\s?gen(?:eration)?|usb[- ]?c|lightning)\b',
                                          title.casefold())))
        if variant:
            variant_signatures.add(variant)
        accepted.append((listing_id, title))

    conflict = len(variant_signatures) > 1
    if not accepted or conflict:
        return None, [], conflict
    canonical = normalize_ocr_query(query) if kind != 'gtin' else min(title for _, title in accepted)
    ids = list(dict.fromkeys(listing_id for listing_id, _ in accepted))
    return canonical, ids, False


def ocr_query_candidates(hints: list) -> list[dict[str, str]]:
    """Rank OCR label blocks and return at most one code plus one name query."""
    blocks = {}
    for index, hint in enumerate(hints):
        get = hint.get if isinstance(hint, dict) else lambda key, default=None: getattr(hint, key, default)
        confidence = float(get('confidence', 0))
        if confidence < .55:
            continue
        region = get('region', 'unknown')
        if region == 'frame':
            continue
        group = (region, int(get('group', 0)))
        blocks.setdefault(group, []).append((int(get('line', index)), -confidence,
                                             str(get('type', 'raw')), str(get('text', ''))))

    region_rank = {'label': 0, 'foreground': 1, 'unknown': 2, 'frame': 3}
    ranked = []
    for (region, group), lines in blocks.items():
        lines.sort(key=lambda row: row[0])
        text = ' '.join(row[3] for row in lines)
        folded = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()
        tokens = re.findall(r'[a-z0-9]+', folded, re.I)
        code_matches = []
        for _, _, hint_type, line in lines:
            if hint_type not in ('model', 'part', 'isbn'):
                continue
            code_matches.extend(re.findall(r'(?<![A-Za-z0-9])(?:[A-Z]{1,6}[- ]?\d{2,8}[A-Z0-9]*|\d{9}[0-9Xx]|\d{13})(?![A-Za-z0-9])', line, re.I))
        filtered = []
        for token in tokens:
            lower = token.casefold()
            if lower in _GENERIC_VISUAL_WORDS or lower in _STOP or lower in {'eau', 'de', 'parfum', 'spray', 'made', 'ml', 'oz', 'gb', 'tb'}:
                continue
            if token.isdigit() or re.fullmatch(r'\d+(?:ml|oz|gb|tb)', lower):
                continue
            if lower not in filtered:
                filtered.append(lower)
        name = ' '.join(filtered[:8])
        score = (-region_rank.get(region, 2), len(filtered), -sum(line[1] for line in lines), -group)
        ranked.append((score, region, code_matches, name))
    ranked.sort(reverse=True)
    if not ranked:
        return []
    _, region, codes, name = ranked[0]
    result = []
    if codes:
        code = re.sub(r'\s+', '', codes[0])
        if 1 <= len(code) <= 100:
            result.append({'kind': 'model', 'query': code})
    if len(name.split()) >= 2 and 1 <= len(name) <= 100:
        candidate = {'kind': 'ocr', 'query': name}
        if candidate not in result:
            result.append(candidate)
    return result[:2]


def visual_category_query(titles: list[str]) -> str | None:
    """Return a broad product type only when visual results strongly agree."""
    if len(titles) < 10:
        return None
    counts = Counter()
    for title in titles:
        counts.update(set(re.findall(r'[a-z0-9]+', title.lower())))
    threshold = max(8, int(len(titles) * .60 + .999))
    candidates = [word for word in _VISUAL_CATEGORY_WORDS if counts[word] >= threshold]
    broad = {'bottle', 'book', 'bag', 'shoe', 'tool', 'toy'}
    return max(candidates, key=lambda word: (counts[word], word not in broad)) if candidates else None


def visual_label_category(titles: list[str], labels: list[dict]) -> str | None:
    """Use a confident on-device class only when eBay titles corroborate it."""
    if len(titles) < 5:
        return None
    normalized_titles = [set(re.findall(r'[a-z0-9]+', title.lower())) for title in titles]
    matches = []
    for hint in labels:
        if float(hint.get('confidence', 0)) < .35:
            continue
        label = re.sub(r'[^a-z0-9]+', '_', hint.get('label', '').lower()).strip('_')
        for category, aliases in _VISION_CATEGORY_ALIASES.items():
            if label != category.replace(' ', '_') and label not in {
                re.sub(r'[^a-z0-9]+', '_', alias.lower()).strip('_') for alias in aliases
            }:
                continue
            hit_count = sum(any(set(alias.split()) <= title for alias in aliases) for title in normalized_titles)
            threshold = max(5, int(len(titles) * .30 + .999))
            if hit_count >= threshold:
                matches.append((float(hint['confidence']), hit_count, category))
    if not matches:
        return None
    return max(matches)[2]


def visual_market_category(rows: list[dict]) -> str | None:
    """Infer a broad item class from repeated eBay leaf-category evidence."""
    if len(rows) < 8:
        return None
    counts = Counter()
    for row in rows:
        row_categories = set()
        for value in row.get('categories', []):
            name = value.get('categoryName', '') if isinstance(value, dict) else str(value)
            normalized = name.casefold()
            if any(term in normalized for term in ('parts', 'accessories', 'replacement')):
                continue
            for category, aliases in _EBAY_CATEGORY_ALIASES.items():
                if any(alias in normalized for alias in aliases):
                    row_categories.add(category)
        counts.update(row_categories)
    ranked = counts.most_common()
    if not ranked:
        return None
    category, hits = ranked[0]
    threshold = max(6, int(len(rows) * .30 + .999))
    if hits < threshold:
        return None
    if len(ranked) > 1 and hits - ranked[1][1] < max(2, int(len(rows) * .10 + .999)):
        return None
    return category


def visual_category_listing_matches(category: str, title: str, categories: list | None = None) -> bool:
    ebay_aliases = _EBAY_CATEGORY_ALIASES.get(category, ())
    category_names = [item.get('categoryName', '') if isinstance(item, dict) else str(item) for item in (categories or [])]
    if any(alias in name.casefold() for alias in ebay_aliases for name in category_names):
        return True
    aliases = _VISION_CATEGORY_ALIASES.get(category)
    if not aliases:
        return comparable_listing(category, title, 'other')
    tokens = set(re.findall(r'[a-z0-9]+', title.lower()))
    return any(set(re.findall(r'[a-z0-9]+', alias.lower())) <= tokens for alias in aliases)


def comparable_listing(query: str, title: str, category: str, category_name: str = '') -> bool:
    """Cross-category guard against unrelated, collectible, or incomplete listings."""
    if not query.strip() or not title.strip() or _NON_COMPARABLE.search(title):
        return False

    query_tokens = recognition_tokens(query)
    title_tokens = recognition_tokens(title)
    if not query_tokens:
        return False

    # A listing needs meaningful lexical agreement and must name the product type.
    shared = query_tokens & title_tokens
    required = max(1, (len(query_tokens) + 1) // 2)
    if len(shared) < required:
        return False

    # Rare/promotional listings are poor comps for ordinary goods in every category.
    if category != 'collectibles' and _COLLECTIBLE_SIGNALS.search(title):
        return False
    if _SMALL_SAMPLE.search(title) and not _SMALL_SAMPLE.search(query):
        return False

    # If eBay supplies a category, reject obvious category drift. Empty category data
    # is common, so lexical agreement remains the fallback for all product classes.
    category_families = {
        'apparel': ('apparel', 'clothing', 'shoes', 'sneakers', 'fashion'),
        'footwear': ('shoes', 'sneakers', 'boots', 'sandals', 'footwear'),
        'electronics': ('electronics', 'computers', 'phones', 'cameras', 'audio'),
        'media': ('books', 'movies', 'music', 'video games', 'media'),
        # eBay puts sports nutrition bottles under “Shake Bottles & Mixers” and
        # “Protein Shakes & Bodybuilding,” so include marketplace leaf names too.
        'home_goods': ('home', 'garden', 'kitchen', 'household', 'drinkware', 'bottle', 'shake', 'fitness', 'sport', 'perfume', 'fragrance', 'beauty', 'cosmetic'),
        'collectibles': ('collectibles', 'memorabilia', 'trading cards', 'toys'),
    }
    families = category_families.get(category, ())
    if families and category_name and not any(family in category_name.lower() for family in families):
        return False
    return True


def condition_matches(value: str | None, target: str) -> bool:
    """Keep marketplace comps in the seller-selected condition tier."""
    condition = re.sub(r'[^a-z0-9]+', ' ', (value or '').casefold()).strip()
    target = target.casefold().strip()
    if not condition or condition == 'unknown':
        return False
    if target == 'new':
        return condition == 'new' or condition.startswith('new with') or condition.startswith('brand new')
    if target == 'open box':
        return 'open box' in condition
    if target == 'refurbished':
        return 'refurb' in condition or 'remanufactured' in condition
    if target == 'used':
        return not any(term in condition for term in ('new', 'open box', 'refurb', 'remanufactured', 'for parts'))
    return False
