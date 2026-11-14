# -*- coding: utf-8 -*-
"""UNESCO Intangible Cultural Heritage lists.

The export is the Secretariat's own table: titles and descriptions in the
languages UNESCO publishes, not a translation made here.
"""

import html
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
YEARS = Path(ROOT / "_years")
UA = "gi-dataset/1.0"
YEAR_CODES = [
    ("2025", "00025"),
    ("2024", "00024"),
    ("2023", "00021"),
    ("2022", "00020"),
    ("2021", "00019"),
    ("2020", "00018"),
    ("2019", "00017"),
    ("2018", "00015"),
    ("2017", "00014"),
    ("2016", "00013"),
    ("2015", "00012"),
    ("2014", "00011"),
    ("2013", "00010"),
    ("2012", "00007"),
    ("2011", "00005"),
    ("2010", "00004"),
    ("2009", "00003"),
    ("2008", "00002"),
]
LANGS = ("en", "fr", "es", "ru", "ar", "zh")
LIST_URL = "https://ich.unesco.org/en/lists"


def download_years() -> None:
    YEARS.mkdir(exist_ok=True)
    for year, code in YEAR_CODES:
        dest = YEARS / f"{year}.html"
        if dest.exists() and dest.stat().st_size > 500 and dest.read_bytes().rstrip().endswith(b"</html>"):
            print(year, "cached", dest.stat().st_size, flush=True)
            continue
        url = (
            "https://ich.unesco.org/en/lists?inscription%5B%5D="
            + code
            + "&multinational=3&export=1"
        )
        cmd = [
            "curl.exe", "-L", "--max-time", "240", "--connect-timeout", "30",
            "-A", UA, "-o", str(dest), "-w", "%{http_code} %{size_download}", url,
        ]
        print("get", year, flush=True)
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=260)
        tail = (proc.stderr or "")[-180:].replace("\n", " ")
        print(year, proc.stdout.strip(), tail, flush=True)
        if not dest.exists() or not dest.read_bytes().rstrip().endswith(b"</html>"):
            raise SystemExit(f"incomplete {year}")


def cells(row: str) -> list[str]:
    found = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
    cleaned = []
    for cell in found:
        text = re.sub(r"<br\s*/?>", "\n", cell, flags=re.I)
        text = re.sub(r"<[^>]+>", "", text)
        text = html.unescape(text).replace("\xa0", " ").strip()
        cleaned.append(text)
    return cleaned


def index_urls() -> dict[str, str]:
    page = (ROOT / "_unesco_lists.html").read_text(encoding="utf-8", errors="replace")
    urls = {}
    for href, number, _title in re.findall(
        r'href="(https://ich\.unesco\.org/en/[^"]+)" title="Reference: (\d+)">([^<]+)',
        page,
    ):
        urls[number] = href
    return urls


def parse_export(path: Path) -> list[list[str]]:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    rows = []
    for row in re.findall(r"<tr>(.*?)</tr>", raw, re.S):
        parsed = cells(row)
        if not parsed or parsed[0] == "Public ref. number":
            continue
        rows.append(parsed)
    return rows


def pack_lang(row: list[str], start: int) -> dict[str, str]:
    packed = {}
    for offset, lang in enumerate(LANGS):
        value = row[start + offset].strip() if start + offset < len(row) else ""
        if value:
            packed[lang] = value
    return packed


def build() -> None:
    urls = index_urls()
    records = []
    seen = set()
    for year, _code in YEAR_CODES:
        for row in parse_export(YEARS / f"{year}.html"):
            number = row[0].strip()
            if not number or number in seen:
                continue
            seen.add(number)
            titles = pack_lang(row, 13)
            names = [{"lang": lang, "name": titles[lang]} for lang in LANGS if lang in titles]
            states = row[1].strip()
            countries = [part.strip() for part in re.split(r"\s*;\s*", states) if part.strip()]
            records.append(
                {
                    "id": f"UNESCO-{number}",
                    "reference": number,
                    "names": names,
                    "countries_en": states,
                    "countries": countries,
                    "countries_official": {
                        lang: row[1 + offset].strip()
                        for offset, lang in enumerate(LANGS)
                        if 1 + offset < len(row) and row[1 + offset].strip()
                    },
                    "region": row[8].strip() if len(row) > 8 else "",
                    "year": row[9].strip() if len(row) > 9 else year,
                    "decision": row[10].strip() if len(row) > 10 else "",
                    "list": row[11].strip() if len(row) > 11 else "",
                    "scope": row[12].strip() if len(row) > 12 else "",
                    "description": pack_lang(row, 19),
                    "short_description": pack_lang(row, 25),
                    "source": "unesco-ich",
                    "source_url": urls.get(number, LIST_URL),
                    "list_url": LIST_URL,
                }
            )
    out = ROOT / "unesco.jsonl"
    with out.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    missing = [number for number in urls if f"UNESCO-{number}" not in {row["id"] for row in records}]
    print("wrote", len(records), "index", len(urls), "missing", len(missing))
    if missing:
        print("missing sample", missing[:20])


if __name__ == "__main__":
    download_years()
    build()
