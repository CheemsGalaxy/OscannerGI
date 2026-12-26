"""English game UI. Stat map based on Inventory Kamera (MIT)."""
TEXT_MAPS = ("TextMapEN.json", "TextMap_MediumEN.json")

# Normalized UI text -> GOOD key. hp/atk/def become hp_/atk_/def_ when shown as percent.
SUBSTATS = {
    "hp": "hp",
    "atk": "atk",
    "def": "def",
    "elementalmastery": "eleMas",
    "energyrecharge": "enerRech_",
    "critrate": "critRate_",
    "critdmg": "critDMG_",
}
MAIN_STATS = {
    **SUBSTATS,
    "healingbonus": "heal_",
    "physicaldmgbonus": "physical_dmg_",
    **{f"{e}dmgbonus": f"{e}_dmg_"
       for e in ("anemo", "geo", "electro", "hydro", "pyro", "cryo", "dendro")},
}
SLOTS = {
    "floweroflife": "flower",
    "plumeofdeath": "plume",
    "sandsofeon": "sands",
    "gobletofeonothem": "goblet",
    "circletoflogos": "circlet",
}
EQUIPPED = r"^\W*\w{0,3}quip+ed\s*[:：;.]?\s*(?P<name>.+)$"
UNACTIVATED = "unactivated"
ELIXIR = "sanctifyingelixir"
ELEMENTS = {e: e for e in ("anemo", "geo", "electro", "hydro", "pyro", "cryo", "dendro")}
BAG_ARTIFACTS = "artifacts"  # the word before the item count, normalized
BAG_WEAPONS = "weapons"
REFINEMENT = r"rank\s*([1-5])\b"  # 'Refinement Rank 1'
