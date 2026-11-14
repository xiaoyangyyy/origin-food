# -*- coding: utf-8 -*-
"""Official Japan MAFF geographical-indication product summaries."""

import html
import json
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "japan.jsonl"
UA = "gi-dataset/1.0 (public-register research)"

CLASS_MAP = [
    ("tea", "茶", ("tea",)),
    ("coffee", "咖啡", ("coffee",)),
    ("cheese", "奶酪", ("cheese",)),
    ("meat", "肉类", ("meat", "beef", "pork", "chicken", "poultry")),
    ("fish", "鱼和海鲜", ("fish", "shellfish", "seafood", "eel", "clam")),
    ("fruit", "水果", ("fruit", "melon", "cherry", "persimmon", "citrus")),
    ("vegetable", "蔬菜", ("vegetable", "yam", "potato", "turnip", "squash")),
    ("rice", "米", ("rice",)),
    ("vinegar", "醋", ("vinegar",)),
    ("honey", "蜂蜜", ("honey",)),
    ("bakery", "面包点心", ("noodle", "somen", "confection")),
    ("spice", "香料", ("seasoning", "miso", "spice")),
    ("other_food", "其他食物", ()),
]


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=40) as resp:
        return resp.read().decode("utf-8", "replace")


def text_of(fragment: str) -> str:
    fragment = re.sub(r"(?is)<br\s*/?>", "\n", fragment)
    fragment = re.sub(r"(?is)<[^>]+>", " ", fragment)
    fragment = html.unescape(fragment).replace("\xa0", " ")
    return re.sub(r"[ \t]+", " ", fragment).strip()


def h3_sections(page: str) -> dict[str, str]:
    parts = re.split(r"(?is)<h3[^>]*>", page)
    out = {}
    for part in parts[1:]:
        title, _, body = part.partition("</h3>")
        title = text_of(title)
        body = re.split(r"(?is)<h3|<div class=\"outline\"", body, maxsplit=1)[0]
        out[title] = text_of(body)
    return out


def category_of(label: str) -> tuple[str, str]:
    low = label.lower()
    for key, group, words in CLASS_MAP:
        if any(word in low for word in words):
            return key, group
    return "other_food", "其他食物"


def parse(page: str, number: int, url: str) -> dict | None:
    if "Deleted" in page and "Registered name" not in page:
        return None
    title = re.search(r"(?is)<h2[^>]*>(.*?)</h2>", page)
    heading = text_of(title.group(1)) if title else f"Registration No.{number}"
    names_line = re.search(r"(?is)Registered name.*?<br>", page)
    names = []
    if names_line:
        raw = text_of(names_line.group(0))
        raw = re.sub(r"^Registered name\s*\(Transcription\)\s*[:：]\s*", "", raw)
        raw = raw.split("Reference information")[0]
        for piece in re.split(r"[、,]", raw):
            piece = piece.strip(" ;")
            if piece:
                names.append(piece)
    if not names and heading:
        names = [heading]
    sections = h3_sections(page)
    area = sections.get("Production Area", "")
    characteristics = sections.get("Characteristics", "")
    link = sections.get("Link with the Production Area", "")
    product_class = sections.get("Category of Product", "")
    cat, group = category_of(product_class + " " + heading)
    method = characteristics
    if not area and not method:
        return None
    return {
        "id": f"JP-{number}",
        "names": names,
        "category": cat,
        "group": group,
        "source": "japan-maff",
        "countries": ["jp"],
        "status": "REGISTERED",
        "product_class": product_class,
        "geographical_area": area,
        "method": method,
        "link_with_area": link,
        "extract_status": "ok" if area and method else "partial",
        "source_url": url,
    }


def main() -> None:
    rows = []
    for number in range(1, 190):
        url = f"https://www.maff.go.jp/e/policies/intel/gi_act/register/s{number}.html"
        try:
            page = fetch(url)
        except Exception as exc:
            print("miss", number, type(exc).__name__, flush=True)
            continue
        rec = parse(page, number, url)
        if rec:
            rows.append(rec)
            print(number, rec["extract_status"], rec["names"][0][:40], flush=True)
        time.sleep(0.2)
    with OUT.open("w", encoding="utf-8") as fh:
        for rec in rows:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("wrote", len(rows), OUT, flush=True)


if __name__ == "__main__":
    main()
