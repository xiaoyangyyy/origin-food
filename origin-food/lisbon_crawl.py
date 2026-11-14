# -*- coding: utf-8 -*-
"""WIPO Lisbon Express bibliographic export: appellation, area, product.

The public bulk file is lisbon.xml inside
https://lisbon-express.wipo.int/files/lisbon.zip
Production-method text lives in the registration PDFs, not in this export.
"""

import json
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
XML = ROOT / "_lisbon.xml"
OUT = ROOT / "lisbon.jsonl"

SUBCAT = {
    "WINES": ("wine", "酒"),
    "SPIRITS": ("spirit", "酒"),
    "BEER": ("beer", "啤酒"),
    "DAIRY": ("dairy", "乳制品"),
    "FRUITS": ("fruit", "水果"),
    "MEAT": ("meat", "肉类"),
    "VEGE": ("vegetable", "蔬菜"),
    "FISH": ("fish", "鱼和海鲜"),
    "SALTS": ("salt", "食盐"),
}


def text_of(node) -> str:
    if node is None or node.text is None:
        return ""
    return " ".join(node.text.replace("\r", " ").split())


def langs(parent, tag: str) -> dict[str, str]:
    out = {}
    if parent is None:
        return out
    for node in parent.findall(tag):
        lang = (node.get("LANG") or "").upper()
        value = text_of(node)
        if not value and node.find("TEXT") is not None:
            value = text_of(node.find("TEXT"))
        if lang and value:
            out[lang] = value
    return out


def prefer(values: dict[str, str], original: str) -> str:
    if original and values.get(original):
        return values[original]
    for key in ("EN", "FR", "ES"):
        if values.get(key):
            return values[key]
    return next(iter(values.values()), "")


def main() -> None:
    root = ET.parse(XML).getroot()
    rows = []
    for el in root:
        number = el.find("NUMBER")
        if number is None or number.get("STATUS") != "A":
            continue
        category_node = el.find("CATEGORYGR")
        family = category_node.get("ID") if category_node is not None else ""
        sub = text_of(category_node.find("SUB-CAT")) if category_node is not None else ""
        if family == "NONFOOD" and sub != "SALTS":
            continue
        if not family and sub not in SUBCAT:
            continue
        original = (number.get("ORGLANG") or "").upper()
        apps = [text_of(node) for node in el.findall("./APPGR/APP")]
        apps = [name for name in apps if name]
        products = langs(el.find("PRODUCTGR"), "PRODUCT")
        areas = langs(el.find("AREAGR"), "AREA")
        area = prefer(areas, original)
        product = prefer(products, original)
        cat, group = SUBCAT.get(sub, ("other_food", "其他食物"))
        country = text_of(el.find("./COO/CC"))
        legal = prefer(langs(el.find("LEGALGR"), "LEGAL"), original)
        reg_date = text_of(el.find("./REG/DATE"))
        rows.append(
            {
                "id": f"LISBON-{text_of(number)}",
                "names": apps or ([product] if product else []),
                "category": cat,
                "group": group,
                "source": "wipo-lisbon",
                "countries": [country.lower()] if country else [],
                "status": "REGISTERED",
                "registration_date": reg_date,
                "product_class": product,
                "geographical_area": area,
                "method": "",
                "legal_instrument": legal,
                "extract_status": "partial" if area else "no_document",
                "text_source": "lisbon.xml bibliographic record; production method is only in the registration PDF",
                "source_url": "https://lisbon-express.wipo.int/files/lisbon.zip",
            }
        )
    with OUT.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("wrote", len(rows), OUT)


if __name__ == "__main__":
    main()
