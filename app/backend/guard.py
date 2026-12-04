"""Topic guard: keeps LaYRA on agriculture.

A question is allowed when it mentions at least one agriculture term. It is a fast,
deterministic keyword check (no extra model, no latency), so it is a *scope* filter and not a
safety system: a question that smuggles in a farming word will pass, and an unusual farming
question with none of these words will be declined. Extend the lists below to tune it.
"""
from __future__ import annotations

import re

REFUSAL = (
    "I'm here for agriculture only: crops, soil, fertilizers, pests, diseases, irrigation and "
    "everything about farming. Please ask me something in that area and I'll be glad to help."
)

# Word *prefixes*: "fertili" also matches fertilizer, fertilizers, fertilization, fertility...
_PREFIXES = (
    # farming in general
    "agri", "agro", "farm", "crop", "cultiv", "harvest", "sow", "seed", "seedling", "germinat", "nurser",
    "orchard", "vineyard", "greenhouse", "hydropon", "horticult", "agronom", "plantation", "plough", "plow",
    "tractor", "tillage", "mulch", "pollinat", "graft", "pruning", "prune", "livestock", "poultry", "dairy",
    "fodder", "forage", "pasture", "grazing", "aquacult", "fisher", "apicult", "beekeep", "silvicult",
    "agroforest", "kharif", "rabi", "organic", "yield", "fallow", "thresh", "storage of grain", "silage",
    # soil, water, nutrients
    "soil", "loam", "irrigat", "drip", "sprinkler", "drought", "monsoon", "rainfed", "drainage", "fertili",
    "manure", "compost", "vermi", "nitrogen", "phosph", "potash", "potass", "nutrient", "urea", "npk",
    "n.p.k", "lime", "gypsum", "biofertil", "micronutrient", "salinity", "erosion",
    # plant health
    "pest", "insect", "weed", "herbicid", "pesticid", "insecticid", "fungicid", "fungus", "fungal", "blight",
    "mildew", "wilt", "aphid", "nematode", "larva", "caterpillar", "locust", "mite", "borer", "armyworm",
    "whitefly", "thrip", "disease", "pathogen", "infest", "rot", "rust", "smut", "mosaic", "streak", "canker",
    "leaf spot", "symptom", "deficien",
    # crops and produce
    "wheat", "rice", "paddy", "maize", "corn", "barley", "sorghum", "millet", "cereal", "grain", "pulse",
    "legume", "bean", "soy", "lentil", "chickpea", "groundnut", "peanut", "cotton", "jute", "sugarcane",
    "tobacco", "coffee", "cocoa", "cacao", "potato", "tomato", "onion", "garlic", "ginger", "turmeric",
    "chil", "pepper", "cabbage", "cauliflower", "brinjal", "eggplant", "okra", "cucumber", "pumpkin",
    "gourd", "carrot", "radish", "spinach", "lettuce", "cassava", "yam", "banana", "mango", "apple",
    "orange", "citrus", "lemon", "grape", "papaya", "guava", "pomegranate", "coconut", "palm", "cashew",
    "almond", "berry", "melon", "fruit", "vegetable", "flower", "sunflower", "mustard", "rapeseed", "canola",
    "sesame", "oilseed", "tuber", "sweet potato", "plant", "tree", "bamboo", "sapling", "cutting", "bulb",
    "herb", "spice", "tea plant", "rubber", "sisal", "hemp", "alfalfa", "clover", "grass", "straw", "hay",
    "cattle", "buffalo", "goat", "sheep", "chicken", "broiler", "layer", "duck", "turkey", "swine", "piglet",
    "camel", "horse", "donkey", "calf", "heifer", "bull", "ox", "livestock", "honey", "silkworm", "sericult",
    "fish", "shrimp", "tilapia",
    # more domain terms (insects, chemicals, abbreviations, processes)
    "whitefl", "moth", "beetle", "weevil", "grub", "maggot", "thiram", "captan", "mancozeb", "glyphosate",
    "spodoptera", "exempta", "npv", "cbb", "cmd", "dormancy", "hybridi", "top-dress", "topdress", "desiccant",
    "eutroph", "milking", "beef", "mechaniz", "embryo", "humid", "moisture", "sanitation control", "lifecycle of",
    "cultural method", "monocultur", "macronutrient", "barn", "rancher", "neonicotinoid", "cbsd", "animal care",
    "animal feed", "ecosystem service", "water capacity", "water use", "genetic modif", "rogue", "biocontrol", "biological control", "resistan", "tolerant variet", "spacing", "stubble",
    "residue", "tillering", "ripen", "maturity", "shelf life", "post-harvest", "postharvest", "cold storage",
)

# Short or ambiguous words that must match as a whole word.
_EXACT = (
    "pea", "peas", "tea", "oat", "oats", "bee", "bees", "cow", "cows", "pig", "pigs", "hen", "hens",
    "egg", "eggs", "ph", "gram", "ragi", "jowar", "bajra", "dal", "ox", "oxen", "cane", "palm", "soya",
    "npk", "dap", "mop", "ipm", "gmo", "gmos", "hybrid", "hybrids", "variety", "varieties", "rain",
    "rainfall", "climate", "season", "seasonal", "stem", "root", "roots", "leaf", "leaves", "bud",
    "buds", "branch", "pod", "pods", "sap", "bloom", "fruit", "fruits", "bark", "canopy", "land",
    "field", "fields", "garden", "gardening", "lawn", "pond", "barn", "stable", "shed", "silo", "farmer",
    "farmers", "kisan", "spray", "sprayer", "tiller", "weeding",
)

_ANYWHERE = (  # long, unambiguous stems: match even in the middle of a word (e.g. "intercropping")
    "crop", "farm", "agri", "irrigat", "fertili", "harvest", "cultiv", "livestock", "manure", "compost",
    "pollinat", "mulch", "soil", "seedling", "germinat",
)

_PATTERN = re.compile(
    r"(?:" + "|".join(re.escape(p) for p in _ANYWHERE) + r")"
    r"|(?<![a-z])(?:" + "|".join(re.escape(p) for p in sorted(set(_PREFIXES), key=len, reverse=True)) + r")"
    r"|(?<![a-z])(?:" + "|".join(re.escape(w) for w in _EXACT) + r")(?![a-z])"
)


def is_agriculture(text: str) -> bool:
    """True when the text mentions at least one agriculture-related term."""
    return _PATTERN.search(text.lower()) is not None
