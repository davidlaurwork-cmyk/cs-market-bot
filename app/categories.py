"""Item categories used by the Discover table, heatmap and filters."""
CATS = {
    "Rifles": ["AK-47", "M4A4", "M4A1-S", "FAMAS", "Galil AR", "AUG", "SG 553"],
    "Snipers": ["AWP", "SSG 08", "SCAR-20", "G3SG1"],
    "Pistols": ["Glock-18", "USP-S", "P2000", "P250", "Five-SeveN", "Tec-9", "CZ75-Auto",
                "Desert Eagle", "Dual Berettas", "R8 Revolver", "Zeus x27"],
    "SMGs": ["MP9", "MAC-10", "MP7", "MP5-SD", "UMP-45", "P90", "PP-Bizon"],
    "Heavy": ["Nova", "XM1014", "Sawed-Off", "MAG-7", "M249", "Negev"],
}
_WEAPON_CAT = {w: c for c, ws in CATS.items() for w in ws}
ORDER = ["Knives", "Gloves", "Rifles", "Snipers", "Pistols", "SMGs", "Heavy", "Stickers",
         "Cases", "Charms", "Agents", "Patches", "Music kits", "Graffiti", "Other"]


def category(name):
    if name.startswith("★"):
        return "Gloves" if ("Gloves" in name or "Wraps" in name) else "Knives"
    for prefix, cat in (("Sticker |", "Stickers"), ("Charm |", "Charms"), ("Patch |", "Patches"),
                        ("Music Kit |", "Music kits"), ("StatTrak™ Music Kit |", "Music kits"),
                        ("Sealed Graffiti |", "Graffiti")):
        if name.startswith(prefix):
            return cat
    if " | " not in name and any(k in name for k in ("Case", "Capsule", "Package", "Souvenir")):
        return "Cases"
    w = name.split(" | ")[0].replace("StatTrak™ ", "").replace("Souvenir ", "")
    return _WEAPON_CAT.get(w, "Other")


WEAR_ABBR = {"Factory New": "FN", "Minimal Wear": "MW", "Field-Tested": "FT",
             "Well-Worn": "WW", "Battle-Scarred": "BS"}
