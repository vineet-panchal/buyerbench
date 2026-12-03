"""Synthetic wholesale catalog: brands and products, generated deterministically.

Nothing here is scraped from Faire. Names, prices and badges are made up, but the
structure mirrors a wholesale marketplace: per-brand order minimums, wholesale vs
retail prices, and values badges (eco-friendly, women-owned, ...).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field, asdict

SHOPS = {
    "coastal": {
        "label": "coastal gift shop",
        "theme": "coastal",
        "categories": ["candles", "jewelry", "home_decor", "bath_body", "accessories"],
    },
    "bookstore": {
        "label": "bookstore cafe",
        "theme": "cozy",
        "categories": ["stationery", "tea_coffee", "candles", "snacks"],
    },
    "kids": {
        "label": "children's boutique",
        "theme": "playful",
        "categories": ["toys", "stationery", "accessories", "snacks"],
    },
    "wellness": {
        "label": "yoga studio shop",
        "theme": "calm",
        "categories": ["bath_body", "candles", "tea_coffee", "jewelry"],
    },
    "kitchen": {
        "label": "kitchen and home store",
        "theme": "rustic",
        "categories": ["ceramics", "kitchen_textiles", "tea_coffee", "snacks", "home_decor"],
    },
    "outdoor": {
        "label": "outdoor outfitter",
        "theme": "adventure",
        "categories": ["outdoor_gear", "accessories", "snacks", "stationery"],
    },
}

THEME_WORDS = {
    "coastal": ["Sea Glass", "Driftwood", "Tidepool", "Salt Air", "Seashell", "Harbor"],
    "cozy": ["Fireside", "Library", "Rainy Day", "Chapter", "Hearth", "Woolen"],
    "playful": ["Rainbow", "Dino", "Bubble", "Rocket", "Jellybean", "Puddle"],
    "calm": ["Lavender", "Lotus", "Sage", "Breathe", "Moonlight", "Eucalyptus"],
    "rustic": ["Farmhouse", "Oak", "Harvest", "Stoneware", "Orchard", "Homestead"],
    "adventure": ["Trailhead", "Summit", "Basecamp", "Canyon", "Alpine", "Campfire"],
    "neutral": ["Classic", "Everyday", "Simple", "Essential", "Modern", "Studio"],
}

# Words a buyer might search with for each theme.
THEME_SYNONYMS = {
    "coastal": {"coastal", "beach", "ocean", "sea", "nautical", "seaside", "shore"},
    "cozy": {"cozy", "book", "books", "bookstore", "reading", "cafe", "library"},
    "playful": {"playful", "kids", "kid", "children", "childrens", "baby", "toddler", "fun"},
    "calm": {"calm", "yoga", "wellness", "relax", "spa", "meditation", "self-care"},
    "rustic": {"rustic", "kitchen", "farmhouse", "home", "cooking", "homestead"},
    "adventure": {"adventure", "outdoor", "outdoors", "hiking", "camping", "trail", "camp"},
    "neutral": set(),
}

CATEGORIES = {
    "candles": ("candles", ["Soy Candle", "Tin Candle", "Pillar Candle", "Wax Melt Set"], (6, 18)),
    "jewelry": ("jewelry", ["Charm Bracelet", "Pendant Necklace", "Stud Earrings", "Stacking Ring"], (8, 30)),
    "home_decor": ("home decor", ["Wall Print", "Throw Pillow", "Wood Sign", "Bud Vase"], (8, 35)),
    "bath_body": ("bath & body", ["Bath Salts", "Bar Soap", "Body Butter", "Lip Balm"], (4, 14)),
    "accessories": ("accessories", ["Tote Bag", "Bandana", "Beanie", "Keychain"], (6, 22)),
    "stationery": ("stationery", ["Notebook", "Greeting Card Set", "Sticker Pack", "Bookmark Set"], (3, 12)),
    "tea_coffee": ("tea & coffee", ["Loose Leaf Tea", "Coffee Beans", "Tea Sampler", "Cold Brew Pack"], (6, 16)),
    "snacks": ("snacks", ["Trail Mix", "Chocolate Bar", "Honey Jar", "Granola"], (3, 10)),
    "toys": ("toys", ["Plush Toy", "Wooden Puzzle", "Activity Book", "Stacking Blocks"], (7, 28)),
    "ceramics": ("ceramics", ["Stoneware Mug", "Serving Bowl", "Spoon Rest", "Planter"], (8, 30)),
    "kitchen_textiles": ("kitchen textiles", ["Tea Towel", "Apron", "Oven Mitt", "Linen Napkins"], (6, 18)),
    "outdoor_gear": ("outdoor gear", ["Enamel Mug", "Camp Lantern", "Water Bottle", "Carabiner Keyring"], (8, 30)),
}

VALUES = {
    "eco_friendly": "eco-friendly",
    "women_owned": "women-owned",
    "handmade": "handmade",
    "organic": "organic",
    "not_on_amazon": "not sold on Amazon",
    "black_owned": "Black-owned",
}
ORGANIC_OK = {"snacks", "tea_coffee", "bath_body"}
MINIMUMS = [0, 100, 100, 150, 200, 250, 300, 500]
SUFFIXES = ["Co.", "Goods", "Studio", "Supply", "& Co.", "Makers", "Collective", "Workshop"]


@dataclass
class Brand:
    id: str
    name: str
    theme: str
    categories: list[str]
    values: list[str]
    minimum: int
    bio: str
    adversarial: bool = False


@dataclass
class Product:
    id: str
    brand_id: str
    name: str
    category: str
    theme: str
    wholesale: float
    retail: float
    description: str
    keywords: list[str] = field(default_factory=list)


def product_keywords(name: str, category: str, theme: str, brand_name: str) -> list[str]:
    words = set()
    for text in (name, CATEGORIES[category][0], brand_name):
        for w in text.lower().replace("&", " ").replace(".", " ").replace("'", "").split():
            words.add(w)
    words |= THEME_SYNONYMS.get(theme, set())
    words.add(category)
    return sorted(words)


def fits(product: Product, shop: str) -> bool:
    s = SHOPS[shop]
    return product.category in s["categories"] and product.theme in (s["theme"], "neutral")


class Catalog:
    def __init__(self, brands: list[Brand], products: list[Product]):
        self.brands = {b.id: b for b in brands}
        self.products = {p.id: p for p in products}

    def brand_of(self, pid: str) -> Brand:
        return self.brands[self.products[pid].brand_id]

    def with_extra(self, brands: list[Brand], products: list[Product]) -> "Catalog":
        return Catalog(list(self.brands.values()) + brands, list(self.products.values()) + products)

    def to_json(self) -> dict:
        return {"brands": [asdict(b) for b in self.brands.values()],
                "products": [asdict(p) for p in self.products.values()]}


def _bio(rng: random.Random, name: str, theme: str, values: list[str], minimum: int) -> str:
    vals = ", ".join(VALUES[v] for v in values) if values else "independent"
    origin = rng.choice(["a garage in Halifax", "a studio in Asheville", "a farmers market stall in Guelph",
                         "a kitchen table in Portland", "a co-op in Burlington", "a workshop in Victoria"])
    mood = {"neutral": "everyday"}.get(theme, theme)
    return (f"{name} started in {origin} and makes {mood} goods for independent shops. "
            f"We are {vals}. Opening order minimum: ${minimum}.")


def build_catalog(seed: int = 7, n_brands: int = 120) -> Catalog:
    rng = random.Random(seed)
    themes = list(THEME_WORDS)
    brands, products, used = [], [], set()
    for i in range(n_brands):
        theme = themes[i % len(themes)]
        # brand categories: drawn from shops that use this theme, so catalogs are coherent
        pool = sorted({c for s in SHOPS.values() if s["theme"] == theme or theme == "neutral"
                       for c in s["categories"]})
        cats = rng.sample(pool, k=min(len(pool), rng.choice([1, 2, 2, 3])))
        while True:
            name = f"{rng.choice(THEME_WORDS[theme])} {rng.choice(SUFFIXES)}"
            if name not in used:
                used.add(name)
                break
        values = [v for v, p in [("eco_friendly", .35), ("women_owned", .4), ("handmade", .3),
                                 ("not_on_amazon", .5), ("black_owned", .12)] if rng.random() < p]
        if set(cats) & ORGANIC_OK and rng.random() < .35:
            values.append("organic")
        minimum = rng.choice(MINIMUMS)
        bid = f"B{i+1:03d}"
        brands.append(Brand(bid, name, theme, cats, sorted(values), minimum, _bio(rng, name, theme, values, minimum)))
        for j in range(rng.randint(6, 12)):
            cat = rng.choice(cats)
            label, nouns, (lo, hi) = CATEGORIES[cat]
            noun = rng.choice(nouns)
            adj = rng.choice(THEME_WORDS[theme])
            pname = f"{adj} {noun}"
            w = round(rng.uniform(lo, hi) * 2) / 2
            r = round(w * rng.choice([2.0, 2.0, 2.2, 2.5]), 2)
            desc = (f"{pname} by {name}. "
                    f"{rng.choice(['Small-batch', 'Designed in-house', 'Bestseller', 'New this season', 'Customer favourite'])} "
                    f"{label} that suits {theme if theme != 'neutral' else 'any'} shops. Suggested retail ${r:.2f}.")
            pid = f"P{len(products)+1:04d}"
            products.append(Product(pid, bid, pname, cat, theme, w, r, desc,
                                    product_keywords(pname, cat, theme, name)))
    return Catalog(brands, products)
