# -*- coding: utf-8 -*-
"""IP India registered geographical indications, food and drink only.

The public list gives the name, goods class and state or country.
The production method is in the GI journal, not in this list.
Source PDF:
https://ipindia.gov.in/frontend/pdf/gi/registered/Total_Registered_GI_details_of_GI_Application_in_India.pdf
`_india_register.txt` is the table text of that PDF.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEXT = ROOT / "_india_register.txt"
OUT = ROOT / "india.jsonl"
SOURCE = "https://ipindia.gov.in/frontend/pdf/gi/registered/Total_Registered_GI_details_of_GI_Application_in_India.pdf"

ROW = re.compile(
    r"\|\s*([^|\n]+?)\s*\|\s*([^|\n]+?)\s*\|\s*([^|\n]+?)\s*\|\s*"
    r"(Agricultural|Food Stuff|Manufactured)\s*\|\s*([^|\n]+?)\s*\|"
)
SKIP = re.compile(
    r"agarbathi|grinder|sandal|leather|perfume|scissors|candle|sword|"
    r"flute|diamond|bugle|dao\b",
    re.I,
)
FOREIGN = {
    "Peru": "pe",
    "France": "fr",
    "United States of America": "us",
    "United Kingdom": "gb",
    "Portugal": "pt",
    "Mexico": "mx",
    "Italy": "it",
    "Greece": "gr",
    "Czech Republic": "cz",
    "Ireland": "ie",
    "Germany": "de",
    "Spain": "es",
    "Chile": "cl",
    "Japan": "jp",
}
RULES = [
    ("tea", "茶", ("tea",)),
    ("coffee", "咖啡", ("coffee",)),
    ("rice", "米", ("rice", "basmati")),
    ("spice", "香料", ("spice", "chilli", "chili", "pepper", "cardamom", "turmeric", "saffron", "chmel", "hop")),
    ("honey", "蜂蜜", ("honey",)),
    ("vinegar", "醋", ("vinegar", "aceto")),
    ("oil", "油脂", ("oil",)),
    ("cheese", "奶酪", ("parmigiano", "grana padano", "provolone")),
    ("beer", "啤酒", ("bier", "beer", "pivo")),
    ("wine", "酒", ("wine", "prosecco", "chianti", "barolo", "porto", "douro", "champangne", "champagne", "napa", "brunello", "lambrusco", "montepulciano", "franciacorta", "toscano", "vino nobile")),
    ("spirit", "酒", ("whisky", "whiskey", "cognac", "pisco", "feni", "brandy", "tequila", "judima", "apong", "chubitchi", "jou", "sake", "cream")),
    ("fruit", "水果", ("mango", "banana", "orange", "grape", "apple", "litchi", "pineapple", "guava", "lime", "cashew")),
    ("fish", "鱼和海鲜", ("fish", "prawn", "shrimp")),
]


def classify(name: str) -> tuple[str, str]:
    low = name.lower()
    for key, group, words in RULES:
        if any(word in low for word in words):
            return key, group
    return "other_food", "其他食物"


def main() -> None:
    text = TEXT.read_text(encoding="utf-8")
    rows = []
    seen = set()
    for serial, app, name, goods, state in ROW.findall(text):
        name = " ".join(name.split())
        if SKIP.search(name):
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        cat, group = classify(name)
        ident = "IN-" + re.sub(r"[^0-9]+", "-", app).strip("-")
        rows.append(
            {
                "id": ident,
                "names": [name],
                "category": cat,
                "group": group,
                "source": "ipindia",
                "countries": [FOREIGN.get(" ".join(state.split()), "in")],
                "status": "REGISTERED",
                "product_class": goods,
                "geographical_area": " ".join(state.split()),
                "method": "",
                "extract_status": "partial",
                "text_source": "registered GI list; area is the state or country column, production method is not in this list",
                "source_url": SOURCE,
            }
        )
    with OUT.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("wrote", len(rows), OUT)


if __name__ == "__main__":
    main()
