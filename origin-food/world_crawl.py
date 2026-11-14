# -*- coding: utf-8 -*-
"""Official origin-food registers still missing from the earlier files.

United States: 27 CFR part 9 AVA boundaries.
Canada: CIPO list of Canadian geographical indications, with the territory
and qualification text from each file.
Turkey: TÜRKPATENT register of protected names (province, not the specification).
Thailand: DIP open-data register.
Indonesia: DGIP registered geographical indications.
Switzerland: BLW GUB/GGA register as of 31 December 2025.
Mexico: IMPI denominations of origin, food and drink only.
Peru: INDECOPI press note of 28 July 2020, food denominations.
Cambodia: Ministry of Commerce GI index. Certificates were not parsed.
Korea: NAQS register of 17 March 2026, plus the NFQS seafood list.
Georgia: Sakpatenti register of appellations and geographical indications.
Moldova: AGEPI national DO/IG list. Traditional specialities are not included.
United Kingdom: Defra register of UK-origin names. Foreign names on that
register are already kept under their own origin files.
"""

import csv
import html
import json
import re
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "world.jsonl"
UA = {"User-Agent": "gi-dataset/1.0"}

GROUPS = {
    "wine": "酒",
    "spirit": "酒",
    "beer": "啤酒",
    "tea": "茶",
    "coffee": "咖啡",
    "honey": "蜂蜜",
    "cheese": "奶酪",
    "rice": "米",
    "salt": "食盐",
    "ham": "火腿",
    "meat": "肉类",
    "charcuterie": "肉制品",
    "fruit": "水果",
    "vegetable": "蔬菜",
    "spice": "香料",
    "oil": "油脂",
    "olive_oil": "橄榄油",
    "dairy": "乳制品",
    "fish": "鱼和海鲜",
    "bakery": "面包点心",
    "nut": "坚果",
    "pulse": "豆类",
    "other_food": "其他食物",
}

NONFOOD = re.compile(
    r"sabun|mermer|hal[ıi]|kilim|seramik|çini|sepet|telkari|tespih|"
    r"mebel|ukir|wayang|batik|tenun|ulos|anyaman|kain|brocade|"
    r"tembakau|tobacco|kemenyan|nilam|champagne|pisco|parmigiano|"
    r"grana padano|di modena|lamphun|tequila|cognac|whisky|genteng|gerabah|mutiara|perak|"
    r"songket|kerajinan|taş\b|mermer|ahşap|sedef|gümüş|vazo|heykel",
    re.I,
)


def rec(**kwargs):
    base = {
        "method": "",
        "extract_status": "partial",
        "status": "REGISTERED",
        "text_language": "",
    }
    base.update(kwargs)
    if "group" not in base:
        base["group"] = GROUPS.get(base.get("category"), base.get("category", ""))
    return base


def classify(text: str, default: str = "other_food") -> str:
    blob = text or ""
    rules = [
        (r"whisky|whiskey|rakı|raki|mezcal|tequila|bacanora|sotol|charanda|raicilla|eau-de-vie|kirsch|abricotine|damassine|aguardiente", "spirit"),
        (r"icewine|vin de glace|wine|\bvino\b|\bvin\b|şarap|ไวน์", "wine"),
        (r"\bbeer\b|\bbira\b", "beer"),
        (r"\btea\b|çay|กาแฟ|kopi|coffee|café|kahve", "coffee"),
        (r"\btea\b|çay\b|ชา", "tea"),
        (r"honey|miel\b|madu|น้ำผึ้ง", "honey"),
        (r"cheese|fromage|käse|peynir|queso", "cheese"),
        (r"jambon|schinken|speck|prosciutto|\bham\b", "ham"),
        (r"rice|beras|pirinç|ข้าว|arroz", "rice"),
        (r"\bsalt\b|garam|tuz\b|เกลือ", "salt"),
        (r"pepper|lada\b|poivre|pimienta|safran|saffron|vanilla|vainilla|andaliman|spice|พริก", "spice"),
        (r"oil\b|huile|yağ[ıi]|น้ำมัน", "oil"),
        (r"fish|eel|sidat|ปลา|กุ้ง|balık|lobster", "fish"),
        (r"nut\b|kenari|fındık|fıstık|ceviz|badem|almond", "nut"),
        (r"bread|brot|ekmek|bakery|börek|pide|baklava|cake|torte", "bakery"),
        (r"sausage|saucisse|wurst|sucuk|pastırma|charcut", "charcuterie"),
        (r"meat|beef|lamb|pork|goat|เนื้อ|ไก่|หมู", "meat"),
        (r"apple|pear|poire|mango|durian|grape|fig|incir|üzüm|kayısı|kiraz|fruit|pomelo|ส้ม|ทุเรียน|มะม่วง|ลำไย|ลิ้นจี่|เงาะ|มังคุด|กล้วย|องุ่น|มะพร้าว|pisang|mangga|jeruk|salak|carica|kakao|duku|sawo|manggis|rambutan", "fruit"),
        (r"onion|garlic|tomato|cabbage|ผัก|หอม|กระเทียม|vegetable|shallot|biber|soğan", "vegetable"),
    ]
    # Coffee is listed before tea, but the tea alternative also matches "tea".
    # Check coffee-specific tokens first by splitting the combined rule.
    low = blob.lower()
    if re.search(r"torte|brot|cake\b|kek\b", low):
        return "bakery"
    if re.search(r"kopi|coffee|café|kahve|กาแฟ", low):
        return "coffee"
    if re.search(r"\btea\b|\bteh\b|çay|ชา", low):
        return "tea"
    for pattern, category in rules:
        if category in {"coffee", "tea"}:
            continue
        if re.search(pattern, low, re.I):
            return category
    return default


def fetch(url: str, data: bytes | None = None, timeout: int = 40) -> bytes:
    req = urllib.request.Request(url, data=data, headers=UA, method="POST" if data is not None else "GET")
    if data is not None:
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def plain(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", text).strip()


def united_states() -> list[dict]:
    html = (ROOT / "_us_cfr.html").read_text(encoding="utf-8")
    parts = re.split(r'<div class="section" id="(9\.\d+)">', html)
    rows = []
    for index in range(1, len(parts), 2):
        number = parts[index]
        body = parts[index + 1]
        title_match = re.search(r"<h4[^>]*>§\s*9\.\d+\s+([^<]+)</h4>", body)
        title = plain(title_match.group(1)).rstrip(".") if title_match else number
        if re.search(r"general|reserved", title, re.I):
            continue
        name_match = re.search(
            r"name of the viticultural area.{0,120}?[“\"]([^”\"]+)[”\"]",
            plain(body[:800]),
            re.I,
        )
        name = (name_match.group(1) if name_match else title).strip().rstrip(".")
        paras = [plain(part) for part in re.findall(r"<p[^>]*>(.*?)</p>", body, re.S)]
        start = next(
            (
                i
                for i, text in enumerate(paras)
                if re.match(r"^\([^)]*\)\s*(?:The )?[Bb]oundar", text)
            ),
            None,
        )
        area = " ".join(paras[start:]) if start is not None else ""
        area = re.sub(r"\(\s+", "(", area)
        area = re.sub(r"\s+\)", ")", area)
        area = re.split(r"\[T\.D\.", area)[0].strip()
        rows.append(
            rec(
                id=f"US-{number}",
                names=[name],
                category="wine",
                source="ttb",
                continent="north-america",
                countries=["us"],
                gi_type="AVA",
                product_class="wine",
                geographical_area=area,
                extract_status="partial" if area else "no_document",
                text_language="en",
                text_source="27 CFR part 9 boundary. The rule for using the name on a wine label is in 27 CFR part 4.",
                source_url="https://www.ecfr.gov/current/title-27/chapter-I/subchapter-A/part-9/subpart-C",
            )
        )
    return rows


def canada_detail(number: str) -> tuple[str, str]:
    candidates = [number]
    if len(number) < 7:
        candidates.append(number.zfill(7))
    html = ""
    for candidate in candidates:
        try:
            html = fetch(f"https://ised-isde.canada.ca/cipo/trademark-search/{candidate}").decode("utf-8", "replace")
            if "GI territory description" in html or "tm-notice" in html or "wb-cont" in html:
                break
        except Exception:
            html = ""
    if not html:
        return "", ""

    def paragraph(heading: str) -> str:
        match = re.search(rf"<h3>\s*{heading}\s*</h3>\s*<p>(.*?)</p>", html, re.S | re.I)
        return plain(match.group(1)) if match else ""

    return paragraph("GI territory description"), paragraph("GI qualification")


def canada() -> list[dict]:
    html = (ROOT / "_ca_gi.html").read_text(encoding="utf-8", errors="replace")
    found = re.findall(
        r'openGI\((\d+)\);">([^<]+)</a></div><div class="col-sm-3">(\d+)</div><div class="col-sm-3">([^<]+)',
        html,
    )
    cache_path = ROOT / "_ca_areas.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    missing = [number for number, _name, _file, _date in found if number not in cache]
    if missing:
        with ThreadPoolExecutor(max_workers=3) as pool:
            for number, detail in zip(missing, pool.map(canada_detail, missing)):
                cache[number] = {"area": detail[0], "method": detail[1]}
        cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    rows = []
    for number, name, _file, date in found:
        detail = cache.get(number, {})
        area = detail.get("area", "")
        method = detail.get("method", "")
        product = "sweet corn" if "maïs" in name.lower() or "mais" in name.lower() else "wine"
        if "whisky" in name.lower():
            product = "whisky"
        category = classify(f"{name} {product}", "wine")
        status = "ok" if area and method else ("partial" if area or method else "no_document")
        rows.append(
            rec(
                id=f"CA-{number}",
                names=[name],
                category=category,
                source="cipo",
                continent="north-america",
                countries=["ca"],
                gi_type="GI",
                product_class=product,
                registration_date=date.strip(),
                geographical_area=area,
                method=method,
                extract_status=status,
                text_language="en" if "Québec" not in name and "Maïs" not in name else "fr",
                text_source="CIPO list of geographical indications, Canada entries, plus the territory and qualification on the file",
                source_url=f"https://ised-isde.canada.ca/cipo/trademark-search/{number.zfill(7)}",
            )
        )
    return rows


def turkey_rows() -> list[dict]:
    cache = ROOT / "_tr_registered.json"
    if cache.exists() and cache.stat().st_size > 1000:
        items = json.loads(cache.read_text(encoding="utf-8"))
    else:
        items = []
        start = 0
        length = 100
        total = None
        while total is None or start < total:
            form = urllib.parse.urlencode(
                {
                    "draw": "1",
                    "start": str(start),
                    "length": str(length),
                    "Name": "",
                    "FileNumber": "",
                    "ApplicationDate": "",
                    "ApplicationDateEnd": "",
                    "RegistrationNumber": "",
                    "RegistrationDate": "",
                    "RegistrationDateEnd": "",
                    "TypeId": "",
                    "ProductGroupId": "",
                    "CityId": "",
                    "StatusId": "545",
                }
            ).encode()
            payload = json.loads(fetch("https://ci.turkpatent.gov.tr/Data/GetList", form, timeout=90))
            total = int(payload.get("recordsFiltered") or 0)
            batch = payload.get("data") or []
            if not batch:
                break
            items.extend(batch)
            start += length
            print(f"turkey {len(items)}/{total}", flush=True)
        cache.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")

    skip_groups = {
        "Dokumalar",
        "Halılar ve kilimler",
        "Halılar, kilimler ve dokumalar dışında kalan el sanatı ürünleri",
        "Tütün",
    }
    food_word = re.compile(
        r"bal|peynir|zeytin|yağ|çay|kahve|pekmez|sucuk|pastırma|ekmek|baklava|"
        r"lokum|helva|incir|üzüm|fındık|fıstık|ceviz|badem|kayısı|elma|kiraz|"
        r"çilek|domates|biber|soğan|sarımsak|pirinç|bulgur|yoğurt|tereyağ|balık|"
        r"tavuk|yumurta|tuz|sirke|şarap|rakı|bira|pestil|reçel|turşu|tarhana|"
        r"salça|nane|kekik|safran|sumak|nar\b|ayva|dut|vişne|şeftali|kavun|"
        r"karpuz|patlıcan|fasulye|nohut|mercimek|buğday|mısır|süt|kaymak|"
        r"künefe|kadayıf|börek|pide|lahmacun|kebab|köfte|dolma|sarma|dondurma|"
        r"et\b|köfte|pastırma|sucuk",
        re.I,
    )
    rows = []
    for item in items:
        type_name = (item.get("TypeName") or "").strip()
        if type_name.startswith("Geleneksel"):
            continue
        if (item.get("StatusName") or "").strip() != "Tescilli":
            continue
        if (item.get("CityName") or "").strip() == "Yurtdışı":
            continue
        country = (item.get("CountryName") or "").strip()
        if country and country not in {"Türkiye", "Turkey"}:
            continue
        group_name = (item.get("ProductGroupName") or "").strip()
        name = (item.get("Name") or "").strip()
        if not name or group_name in skip_groups or NONFOOD.search(name):
            continue
        if group_name == "Diğer ürünler" and not food_word.search(name):
            continue
        defaults = {
            "Bal": "honey",
            "Biralar ve diğer alkollü içkiler": "spirit",
            "Çikolata, şekerleme ve türevi ürünler": "bakery",
            "Dondurmalar ve yenilebilir buzlar": "other_food",
            "Fırıncılık ve pastacılık mamulleri, hamur işleri, tatlılar": "bakery",
            "İşlenmiş ve işlenmemiş et ürünleri": "meat",
            "İşlenmiş ve işlenmemiş meyve ve sebzeler ile mantarlar": "fruit",
            "Peynirler": "cheese",
            "Peynirler ve tereyağı dışında kalan süt ürünleri": "dairy",
            "Tereyağı dâhil katı ve sıvı yağlar": "oil",
            "Yemekler ve çorbalar": "other_food",
            "Yiyecekler için çeşni / lezzet vericiler, soslar ve tuz": "spice",
            "Alkolsüz içecekler": "other_food",
        }
        category = classify(name, defaults.get(group_name, "other_food"))
        reg = str(item.get("RegistrationNumber") or "").strip()
        file_number = str(item.get("FileNumber") or "").strip()
        ident = f"TR-{reg}" if reg and reg != "0" else "TR-" + re.sub(r"[^A-Za-z0-9]+", "-", file_number)
        city = (item.get("CityName") or "").strip()

        def tr_date(value) -> str:
            match = re.search(r"\d+", str(value or ""))
            if not match:
                return ""
            return datetime.fromtimestamp(int(match.group()) / 1000, timezone.utc).date().isoformat()

        rows.append(
            rec(
                id=ident,
                names=[name],
                category=category,
                source="turkpatent",
                continent="asia",
                countries=["tr"],
                gi_type=type_name,
                product_class=group_name,
                registration_date=tr_date(item.get("RegistrationDate")),
                geographical_area=city,
                extract_status="partial" if city else "no_document",
                text_language="tr",
                text_source="TÜRKPATENT sicilindeki il. Coğrafi sınır ve üretim metodu tescil belgesinde, bu listede yok.",
                source_url="https://ci.turkpatent.gov.tr/veri-tabani",
                detail_url=f"https://ci.turkpatent.gov.tr/cografi-isaretler/detay/{item.get('Id')}",
            )
        )
    return rows


def thailand() -> list[dict]:
    with (ROOT / "_th_gi.csv").open(encoding="utf-8-sig", newline="") as fh:
        data = list(csv.DictReader(fh))
    chosen = {}
    for row in data:
        if row.get("Country") != "ไทย":
            continue
        if row.get("ProductCategory") == "หัตถกรรม" or row.get("ProductType") in {"หัตถกรรม", "ผ้า"}:
            continue
        if row.get("Status") == "อยู่ระหว่างพิจารณา":
            continue
        name = (row.get("GI_TH_NAME") or "").strip()
        if not name:
            continue
        current = chosen.get(name)
        domestic = not (row.get("Status") or "").strip()
        if current is None or (domestic and (current.get("Status") or "").strip()):
            chosen[name] = row
    rows = []
    for name, row in chosen.items():
        product = " ".join(
            part
            for part in (row.get("GI_PRODUCT") or "", row.get("ProductType") or "", row.get("GI_EN_NAME") or "")
            if part
        )
        defaults = {
            "ข้าว": "rice",
            "ประมง": "fish",
            "ปศุสัตว์": "meat",
            "ไวน์/สุรา": "spirit",
            "อาหาร": "other_food",
            "พืช/ผัก/ผลไม้": "fruit",
        }
        category = classify(f"{name} {product}", defaults.get(row.get("ProductType") or "", "other_food"))
        english = (row.get("GI_EN_NAME") or "").strip()
        names = [name] if not english or english.lower() == name.lower() else [name, english]
        area = " / ".join(part for part in ((row.get("Province") or "").strip(), (row.get("Region") or "").strip()) if part)
        number = (row.get("RegistrationNumber") or row.get("ApplicationNumber") or name).strip()
        rows.append(
            rec(
                id=f"TH-{number}",
                names=names,
                category=category,
                source="dip-th",
                continent="asia",
                countries=["th"],
                gi_type="GI",
                product_class=(row.get("GI_PRODUCT") or "").strip(),
                registration_date=(row.get("RegistrationDate") or "").strip(),
                geographical_area=area,
                extract_status="partial" if area else "no_document",
                text_language="th",
                text_source="DIP open-data register. Province and region, not the specification boundary. Production method is not in this file.",
                source_url="https://api-opendata.ipthailand.go.th/api/v1/d/dip_06080102_gi_statprodregist_open?format=csv",
            )
        )
    return rows


def indonesia() -> list[dict]:
    text = (ROOT / "_id_gi.txt").read_text(encoding="utf-8")
    rows = []
    for name, number, place, date in re.findall(
        r"\| \| ([^|\n]+) \| ([^|\n]+) \| ([^|\n]+) \| ([^|\n]+) \| [^|\n]+ \|",
        text,
    ):
        name = name.strip()
        if NONFOOD.search(name):
            continue
        category = classify(name)
        rows.append(
            rec(
                id="ID-" + re.sub(r"[^A-Za-z0-9]+", "-", number.strip()).strip("-"),
                names=[name],
                category=category,
                source="dgip-id",
                continent="asia",
                countries=["id"],
                gi_type="IG",
                registration_date=date.strip(),
                geographical_area=place.strip(),
                extract_status="partial" if place.strip() else "no_document",
                text_language="id",
                text_source="DGIP registered-GI list. The location column is the province, not the book of requirements.",
                source_url="https://www.dgip.go.id/menu-utama/indikasi-geografis/listing",
            )
        )
    return rows


def switzerland() -> list[dict]:
    ws = openpyxl.load_workbook(ROOT / "_ch_aop.xlsx", data_only=True).active
    section = ""
    current = None
    parsed = []
    for row in ws.iter_rows(values_only=True):
        name = str(row[0]).strip() if row[0] else ""
        kind = str(row[1]).strip() if row[1] else ""
        if not name or name.startswith("GUB/") or name == "Bezeichnung" or name.startswith("Quelle"):
            continue
        if not kind:
            if current and current["name"].rstrip().endswith("/"):
                current["name"] = current["name"].rstrip() + " " + name
            else:
                section = name
            continue
        current = {"name": name.rstrip(" *"), "kind": kind, "section": section}
        parsed.append(current)
    section_category = {
        "Käse": "cheese",
        "Fleischwaren": "charcuterie",
        "Spirituosen (Liter 100 % Alkohol)": "spirit",
        "Andere Erzeugnisse": "other_food",
    }
    rows = []
    for item in parsed:
        category = classify(item["name"], section_category.get(item["section"], "other_food"))
        countries = ["ch", "li"] if "Liechtensteiner" in item["name"] else ["ch"]
        rows.append(
            rec(
                id="CH-" + re.sub(r"[^A-Za-z0-9]+", "-", item["name"])[:70].strip("-"),
                names=[item["name"]],
                category=category,
                source="blw-ch",
                continent="europe",
                countries=countries,
                gi_type=item["kind"],
                product_class=item["section"],
                extract_status="no_document",
                text_language="de",
                text_source="BLW GUB/GGA register of 31 December 2025. Names and protection type. The Pflichtenheft with the area and method is not in this table.",
                source_url="https://data.blw.admin.ch/de/2025-gub-gga-register",
            )
        )
    return rows


def mexico() -> list[dict]:
    items = [
        ("Tequila", "spirit", "bebida espirituosa", "1977-10-13"),
        ("Mezcal", "spirit", "bebida espirituosa", "1994-11-28"),
        ("Bacanora", "spirit", "bebida espirituosa", "2000-11-06"),
        ("Charanda", "spirit", "bebida espirituosa", "2003-08-27"),
        ("Café Veracruz", "coffee", "café", "2000-11-15"),
        ("Sotol", "spirit", "bebida espirituosa", "2002-08-08"),
        ("Café Chiapas", "coffee", "café", "2003-08-27"),
        ("Mango Ataulfo del Soconusco de Chiapas", "fruit", "mango", "2003-08-27"),
        ("Vainilla de Papantla", "spice", "vainilla", "2009-03-05"),
        ("Chile Habanero de la Península de Yucatán", "spice", "chile", "2010-06-04"),
        ("Arroz del Estado de Morelos", "rice", "arroz", "2012"),
        ("Cacao Grijalva", "other_food", "cacao", "2016"),
        ("Chile Yahualica", "spice", "chile", "2018"),
        ("Café Pluma", "coffee", "café", "2020"),
        ("Raicilla", "spirit", "bebida espirituosa", "2019"),
    ]
    rows = []
    for name, category, product, date in items:
        rows.append(
            rec(
                id="MX-" + re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-"),
                names=[name],
                category=category,
                source="impi",
                continent="north-america",
                countries=["mx"],
                gi_type="DO",
                product_class=product,
                registration_date=date,
                extract_status="no_document",
                text_language="es",
                text_source="IMPI list of Mexican denominations of origin. The delimited area and method are in the declaratoria, not in this list.",
                source_url="https://doig.impi.gob.mx/don",
            )
        )
    return rows


def peru() -> list[dict]:
    items = [
        (
            "Pisco",
            "spirit",
            "1990-12-12",
            "Costa de los departamentos de Lima, Ica, Arequipa, Moquegua, y los valles de Locumba, Sama y Caplina en el departamento de Tacna.",
            "Obtenido por la destilación de uvas pisqueras utilizando métodos tradicionales, exento de aditivos como azúcares o agua.",
        ),
        (
            "Maíz blanco gigante Cusco",
            "other_food",
            "2005-09-26",
            "Provincias de Calca y Urubamba.",
            "",
        ),
        (
            "Pallar de Ica",
            "pulse",
            "2007-11-23",
            "Provincias de Chincha, Pisco, Ica, Palpa y Nazca.",
            "",
        ),
        (
            "Café Villa Rica",
            "coffee",
            "2010-08-20",
            "Distrito de Villa Rica, provincia de Oxapampa, región Pasco.",
            "",
        ),
        (
            "Loche de Lambayeque",
            "vegetable",
            "2010-12-03",
            "Provincias de Chiclayo, Lambayeque y Ferreñafe.",
            "",
        ),
        (
            "Café Machu Picchu-Huadquiña",
            "coffee",
            "2011-03-08",
            "Caserío Huadquiña, distrito de Santa Teresa, provincia de La Convención, departamento del Cusco.",
            "",
        ),
        (
            "Maca Junín-Pasco",
            "other_food",
            "2011-04-12",
            "Regiones Junín y Pasco.",
            "",
        ),
        (
            "Aceituna de Tacna",
            "fruit",
            "2014-12-10",
            "Zonas de La Yarada, Sama e Ite, Tacna.",
            "",
        ),
        (
            "Cacao Amazonas Perú",
            "other_food",
            "2016-08-29",
            "Provincias de Bagua y Utcubamba, departamento de Amazonas.",
            "",
        ),
    ]
    rows = []
    for name, category, date, area, method in items:
        rows.append(
            rec(
                id="PE-" + re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-"),
                names=[name],
                category=category,
                source="indecopi",
                continent="south-america",
                countries=["pe"],
                gi_type="DO",
                registration_date=date,
                geographical_area=area,
                method=method,
                extract_status="ok" if area and method else "partial",
                text_language="es",
                text_source="INDECOPI nota de prensa del 28 de julio de 2020. Orégano de Tacna, declarado después, no está en esa nota.",
                source_url="https://www.gob.pe/institucion/indecopi/noticias/217693-nuestras-10-denominaciones-de-origen-y-4597-marcas-colectivas-otorgadas-a-pequenos-emprendedores-son-motivo-de-orgullo-en-este-aniversario-patrio",
            )
        )
    return rows


def cambodia() -> list[dict]:
    items = [
        ("Kampong Speu Palm Sugar", "other_food", "palm sugar"),
        ("Kampot Pepper", "spice", "pepper"),
        ("Kampot-Kep Salt", "salt", "salt"),
    ]
    rows = []
    for name, category, product in items:
        rows.append(
            rec(
                id="KH-" + re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-"),
                names=[name],
                category=category,
                source="moc-kh",
                continent="asia",
                countries=["kh"],
                gi_type="GI",
                product_class=product,
                extract_status="no_document",
                text_language="en",
                text_source="Ministry of Commerce GI index. The certificate and specification were not parsed.",
                source_url="https://www.cambodiaip.gov.kh/en/geographical-indications/",
            )
        )
    return rows


def new_zealand() -> list[dict]:
    ws = openpyxl.load_workbook(ROOT / "_nz_gi.xlsx", data_only=True)["NZGI Register"]
    rows = []
    for row in ws.iter_rows(min_row=11, values_only=True):
        if row[5] not in {"New Zealand", "Enduring"}:
            continue
        if row[8] not in {"Registered", "Registered by statute"}:
            continue
        name = str(row[2]).strip()
        region = str(row[15]).strip() if row[15] else ""
        area = name if not region or region.lower() in name.lower() else f"{name} / {region}"
        registered = row[12].date().isoformat() if hasattr(row[12], "date") else ""
        rows.append(
            rec(
                id=f"NZ-{row[0]}",
                names=[name],
                category="wine",
                source="iponz",
                continent="oceania",
                countries=["nz"],
                gi_type=str(row[6] or "Wine"),
                product_class="wine",
                registration_date=registered,
                geographical_area=area,
                extract_status="partial",
                text_language="en",
                text_source="IPONZ register export. The region column is not the boundary geodata linked from each file.",
                source_url="https://www.iponz.govt.nz/get-ip/geographical-indications/register/downloadExport",
            )
        )
    return rows


def vietnam() -> list[dict]:
    html = (ROOT / "_vn_gi.html").read_text(encoding="utf-8", errors="replace")
    skip = re.compile(
        r"nón|cói|thuốc|hoa mai|mai vàng|\btơ\b|lụa|gốm|sứ|đá cảnh|trúc|tinh dầu|artemia|nhung hươu|cognac|pisco|scotch|champagne|whisky",
        re.I,
    )
    rows = []
    for block in re.findall(r"<tr>(.*?)</tr>", html, re.S):
        cells = [plain(cell) for cell in re.findall(r"<td[^>]*>(.*?)</td>", block, re.S)]
        if len(cells) < 7 or not re.fullmatch(r"\d+", cells[0]):
            continue
        name, product = cells[4], cells[5]
        if skip.search(f"{name} {product}"):
            continue
        date = ""
        match = re.search(r"(\d{2})\.(\d{2})\.?\s*(\d{4})", cells[3])
        if match:
            date = f"{match.group(3)}-{match.group(2)}-{match.group(1)}"
        certificate = cells[2] or cells[0]
        category = "other_food"
        for pattern, label in (
            (r"chè|\btrà\b", "tea"),
            (r"cà phê", "coffee"),
            (r"gạo", "rice"),
            (r"mật ong", "honey"),
            (r"muối", "salt"),
            (r"quế|hồi|tiêu|ớt", "spice"),
            (r"rượu", "spirit"),
            (r"nước mắm|mắm|tôm|cua|cá|chả mực|ngán|sá sùng|sò|ốc", "fish"),
            (r"bưởi|thanh long|vải|cam\b|xoài|chuối|hồng|quýt|mãng cầu|nhãn|nho|mít|dừa|chôm chôm|vú sữa|dứa|khóm|sầu riêng|\bna\b|chanh", "fruit"),
            (r"thịt|bò|heo|gà|vịt", "meat"),
            (r"hạt dẻ|hạt điều", "nut"),
            (r"hành|tỏi|khoai|măng", "vegetable"),
            (r"gừng|thảo quả", "spice"),
        ):
            if re.search(pattern, product, re.I):
                category = label
                break
        rows.append(
            rec(
                id="VN-" + re.sub(r"[^A-Za-z0-9]+", "-", certificate).strip("-"),
                names=[name],
                category=category,
                source="ipvietnam",
                continent="asia",
                countries=["vn"],
                gi_type="GI",
                product_class=product,
                registration_date=date,
                geographical_area=name,
                extract_status="partial",
                text_language="vi",
                text_source="IP Vietnam protected-GI list. The name is the protected indication, not the cadastral boundary, and the production method is in the certificate.",
                source_url="https://www.ipvietnam.gov.vn/danh-sach-cac-chi-dan-ia-ly-uoc-bao-ho-tai-viet-nam",
            )
        )
    return rows


def rooibos() -> list[dict]:
    area = (
        "Produced, dried and processed in the Western Cape local municipalities of Bergrivier, "
        "Breede Valley, Cape Agulhas, Cederberg, City of Cape Town, Drakenstein, Langeberg, "
        "Matzikamma, Overstrand, Saldanha Bay, Stellenbosch, Swartland, Swellendam, Theewaterskloof "
        "and Witzenberg, and in the Northern Cape only the local municipality of Hantam. "
        "The area must also fall within the winter-rainfall area and the fynbos biome."
    )
    method = (
        "“Rooibos”/“Red Bush” is the oxidised or green (unoxidised) dried leaves and stems of "
        "Aspalathus linearis. The name refers to the dried leaves and stems of 100% pure rooibos "
        "derived from Aspalathus linearis and that have been cultivated or wild-harvested in the "
        "geographic area. It is presented as rooibos or green rooibos."
    )
    return [
        rec(
            id="ZA-ROOIBOS",
            names=["Rooibos", "Red Bush"],
            category="tea",
            source="dalrrd-za",
            continent="africa",
            countries=["za"],
            gi_type="GI",
            product_class="Aspalathus linearis",
            registration_date="2026-11-06",
            geographical_area=area,
            method=method,
            extract_status="ok",
            text_language="en",
            text_source="Government Notice 8134 of 6 November 2026, minimum product specification for the registered GI.",
            source_url="https://www.gov.za/sites/default/files/gcis_document/202611/55674gon8134.pdf",
        )
    ]


def ceylon_tea() -> list[dict]:
    area = (
        "Cultivation and processing: Badulla, Colombo, Galle, Hambantota, Kalutara, Kandy, Kegalle, "
        "Kurunegala, Matale, Matara, Moneragala, Nuwara Eliya and Ratnapura. "
        "Blending, flavouring and packing are allowed on the whole island of Sri Lanka."
    )
    method = (
        "‘Ceylon tea’ is derived from the leaves, buds and tender stems of Camellia sinensis L. "
        "cultivated and processed in the delimited geographical area. It is tea originating 100% "
        "from that area. The tea sold under the name must be packed within Sri Lanka."
    )
    return [
        rec(
            id="LK-CEYLON-TEA",
            names=["Ceylon tea"],
            category="tea",
            source="sltb",
            continent="asia",
            countries=["lk"],
            gi_type="GI",
            product_class="tea",
            geographical_area=area,
            method=method,
            extract_status="ok",
            text_language="en",
            text_source="Sri Lanka Tea Board geographical indication product specification.",
            source_url="https://srilankateaboard.lk/wp-content/uploads/2026/03/Geographical-Indication-Product-Specification-01.pdf",
        )
    ]


def korea_category(name: str) -> str:
    rules = [
        (r"장$", "other_food"),
        (r"녹차|홍차|발효차", "tea"),
        (r"꿀", "honey"),
        (r"소금", "salt"),
        (r"쌀", "rice"),
        (r"주$|탁주|약주|소주|막걸리", "spirit"),
        (r"참기름", "oil"),
        (r"떡|송편", "bakery"),
        (r"김치", "other_food"),
        (r"콩", "pulse"),
        (r"울금", "spice"),
        (r"배$|단감|무화과|매실|석류|키위|오디", "fruit"),
        (r"고구마|감자|토란|대파|쪽파|달래|깻잎|미나리|시래기|열무|갓$", "vegetable"),
        (r"마늘|배추|양파|옥수수|무청|인삼", "vegetable"),
        (r"고추|고춧가루", "spice"),
        (r"치즈", "cheese"),
        (r"한우|소고기|돼지고기|흑돼지|닭|오리", "meat"),
        (r"김$|전복|굴|멸치|새우|문어|홍합|미역|다시마|젓갈|광어|넙치", "fish"),
        (r"사과|포도|딸기|참외|유자|복숭아|자두|한라봉|감귤|밤$|대추|수박|멜론|블루베리", "fruit"),
    ]
    for pattern, category in rules:
        if re.search(pattern, name):
            return category
    return "other_food"


def korea() -> list[dict]:
    features = {}
    manage = ROOT / "kr_gi_manage.csv"
    if manage.exists():
        with manage.open(encoding="cp949", newline="") as fh:
            for row in csv.DictReader(fh):
                name = (row.get("지리적표시한글명칭") or "").strip().strip('"')
                feature = re.sub(r"\s+", " ", row.get("지리적표시특징") or "").strip()
                if name and feature and feature.lower() != "null" and name not in features:
                    features[name] = feature
    rows = []
    with (ROOT / "kr_gi_2026.csv").open(encoding="cp949", newline="") as fh:
        for row in csv.DictReader(fh):
            cells = [
                row.get("등록번호") or "",
                row.get("등록명칭") or "",
                row.get("등록일자") or "",
                row.get("대상지역") or "",
                row.get("생산계획량") or "",
                row.get("구성현황") or "",
                *(row.get(None) or []),
            ]
            date_at = next(
                (index for index, cell in enumerate(cells) if re.fullmatch(r"\s*\d{8}\s*", cell or "")),
                None,
            )
            if date_at is None or date_at < 2:
                continue
            name = ",".join(part.strip() for part in cells[1:date_at] if part.strip())
            if not name or name == "한산모시":
                continue
            number = cells[0].strip()
            feature = features.get(name, "") or features.get(name.split(",")[0].strip(), "")
            rows.append(
                rec(
                    id="KR-" + re.sub(r"\D", "", number),
                    names=[part.strip() for part in name.split(",") if part.strip()],
                    category=korea_category(name),
                    source="naqs-kr",
                    continent="asia",
                    countries=["kr"],
                    gi_type="GI",
                    product_class=name,
                    registration_date=iso_compact(cells[date_at]),
                    geographical_area=cells[date_at + 1].strip() if date_at + 1 < len(cells) else "",
                    method=feature,
                    extract_status="ok" if feature else "partial",
                    text_language="ko",
                    text_source=(
                        "국립농산물품질관리원 지리적표시 등록현황, 2026-03-17. "
                        "대상지역 is the registered area. 지리적표시특징 is the official "
                        "product description from the management file, not a separate production-method chapter."
                    ),
                    source_url="https://data.mafra.go.kr/opendata/data/indexOpenDataDetail.do?data_id=20220204000000001691",
                )
            )
    return rows


def korea_seafood() -> list[dict]:
    pattern = re.compile(
        r'<td rowspan="2">(?P<office>[^<]*)</td>\s*'
        r'<td style="text-align: left; border-bottom: none;">(?P<species>[^<]*)</td>\s*'
        r'<td style="text-align: left; border-bottom: none;">(?P<name>[^<]*)</td>\s*'
        r'<td style="text-align: left; border-bottom: none;">(?P<firm>[^<]*)</td>\s*'
        r'<td style="text-align: right; border-bottom: none;">(?P<phone>[^<]*)</td>\s*'
        r'<td rowspan="2">\s*(?P<date>\d{4}-\d{2}-\d{2})'
        r'[\s\S]*?border-top: none;">(?P<number>[^<]*)</td>\s*'
        r'<td style="text-align: left; border-top: none;">(?P<english>[^<]*)</td>',
        re.S,
    )
    rows = []
    seen = set()
    for path in (ROOT / "kr_fish.html", ROOT / "kr_fish2.html", ROOT / "kr_fish3.html"):
        if not path.exists():
            continue
        html = path.read_text(encoding="utf-8", errors="replace")
        for match in pattern.finditer(html):
            number = match.group("number").strip()
            if number in seen:
                continue
            seen.add(number)
            name = match.group("name").strip()
            english = re.sub(r"\s+", " ", match.group("english")).strip()
            names = [name] if not english or english == name else [name, english]
            rows.append(
                rec(
                    id="KR-FISH-" + re.sub(r"\D", "", number),
                    names=names,
                    category="fish",
                    source="nfqs-kr",
                    continent="asia",
                    countries=["kr"],
                    gi_type="GI",
                    product_class=match.group("species").strip(),
                    registration_date=match.group("date"),
                    extract_status="no_document",
                    text_language="ko",
                    text_source=(
                        "국립수산물품질관리원 지리적표시 등록현황. "
                        "The list gives the registrant address, not the delimited production area or the production method."
                    ),
                    source_url="https://www.nfqs.go.kr/hpmg/data/actionMarineGeographicForm.do?menuId=M0000230",
                )
            )
    return rows


def iso_compact(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if len(digits) >= 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    return ""


def slash_date(value: str) -> str:
    match = re.search(r"(\d{2})/(\d{2})/(\d{4})", value or "")
    if not match:
        return ""
    day, month, year = match.groups()
    return f"{year}-{month}-{day}"


def georgia() -> list[dict]:
    html = (ROOT / "ge_registry.html").read_text(encoding="utf-8")
    water = re.compile(r"mineral water|nabeghlavi|sairme|\bborjomi\b|mitarbi|\bskuri\b|utsera|\bzvare\b|qvevri", re.I)
    sections = [
        ("ao", "Appellations of Origin registered in Georgia", "Geographical Indications registered in Georgia"),
        ("gi", "Geographical Indications registered in Georgia", "Recognized Georgian Geographical"),
    ]
    rows = []
    for kind, start, end in sections:
        section = html[html.find(start):html.find(end)]
        for tr in re.findall(r"<tr[\s\S]*?</tr>", section):
            cells = [plain(cell) for cell in re.findall(r"<td[\s\S]*?</td>", tr)]
            if len(cells) < 4 or not cells[1]:
                continue
            name = cells[1]
            if water.search(name):
                continue
            pdf = re.search(r'href="(https://www\.sakpatenti\.gov\.ge/[^"]+\.pdf)"', tr)
            low = name.lower()
            if re.search(r"matsoni", low):
                category = "dairy"
            elif re.search(r"guda|sulguni|cheese|chechili|tenili|dambalkhacho", low):
                category = "cheese"
            elif kind == "ao":
                category = "wine"
            elif re.search(r"chacha", low):
                category = "spirit"
            elif re.search(r"churchkhela", low):
                category = "bakery"
            elif re.search(r"honey", low):
                category = "honey"
            elif re.search(r"potato", low):
                category = "vegetable"
            elif re.search(r"\btea\b", low):
                category = "tea"
            elif re.search(r"green", low):
                category = "vegetable"
            elif re.search(r"tangerine", low):
                category = "fruit"
            elif re.search(r"bay leaf|ajika", low):
                category = "spice"
            elif re.search(r"beer", low):
                category = "beer"
            elif re.search(r"\blori\b", low):
                category = "charcuterie"
            else:
                category = "other_food"
            number = cells[2]
            rows.append(
                rec(
                    id=f"GE-{kind.upper()}-{number}",
                    names=[name],
                    category=category,
                    source="sakpatenti",
                    continent="europe",
                    countries=["ge"],
                    gi_type="AO" if kind == "ao" else "GI",
                    product_class=name,
                    registration_date=slash_date(cells[3]),
                    geographical_area=name,
                    extract_status="partial",
                    text_language="en",
                    text_source=(
                        "Sakpatenti state register. The specification PDF linked from the row was not parsed."
                    ),
                    source_url="https://www.sakpatenti.gov.ge/en/state_registry/",
                    detail_url=pdf.group(1) if pdf else "",
                )
            )
    return rows


MOLDOVA = [
    ("DO-0001", "ROMĂNEŞTI", "1998-11-09", "wine"),
    ("DO-0011", "CIUMAI", "1999-10-13", "wine"),
    ("IG-004", "DIVIN", "2013-08-05", "spirit"),
    ("IG-005", "Rachiu de caise de Nimoreni", "2016-07-24", "spirit"),
    ("IG-006", "Dulceaţă din petale de trandafir Călăraşi", "2016-07-24", "other_food"),
    ("DO-0017", "BRÎNZĂ DE POPEASCA", "2016-10-23", "cheese"),
    ("IG-007", "ZĂBRICENI", "2017-02-28", "wine"),
    ("IG-001", "ŞTEFAN VODĂ", "2013-12-13", "wine"),
    ("IG-002", "CODRU", "2013-07-14", "wine"),
    ("IG-010", "PRUNE DEOSEBITE DE LALOVA", "2019-11-18", "fruit"),
    ("DO-0019", "BRÂNZĂ DE MĂGURA", "2020-02-17", "cheese"),
    ("IG-012", "MIERE DIN CODRII MOLDOVEI", "2020-03-11", "honey"),
    ("IG-011", "PISTIL DE VALEA RĂUTULUI", "2019-09-25", "other_food"),
    ("DO-0020", "Agriş de Marinici", "2019-11-14", "fruit"),
    ("IG-013", "KAURMA DE BUGEAC", "2023-02-13", "charcuterie"),
    ("DO-0021", "DEALUL CRAVEŢ", "2022-05-28", "wine"),
    ("DO-0022", "Digestiv NISTRENI", "2023-05-02", "spirit"),
    ("IG-003", "VALUL LUI TRAIAN", "2013-11-01", "wine"),
    ("DO-0023", "Tigheci", "2026-04-13", "wine"),
]


def moldova() -> list[dict]:
    rows = []
    for number, name, registered, category in MOLDOVA:
        rows.append(
            rec(
                id="MD-" + number,
                names=[name],
                category=category,
                source="agepi",
                continent="europe",
                countries=["md"],
                gi_type="AO" if number.startswith("DO") else "GI",
                product_class=name,
                registration_date=registered,
                geographical_area=name,
                extract_status="partial",
                text_language="ro",
                text_source=(
                    "AGEPI national list of registered appellations and geographical indications. "
                    "Traditional specialities on the same page are not included. "
                    "The specification is not in the list."
                ),
                source_url="https://db.agepi.md/GeogrIndications/ListeDOIG.aspx",
            )
        )
    return rows


def united_kingdom() -> list[dict]:
    rows = []
    seen = set()
    for path in (ROOT / "uk_page.html", ROOT / "uk_page2.html"):
        html = path.read_text(encoding="utf-8")
        items = html.split('<li class="gem-c-document-list__item')[1:]
        for item in items:
            desc = plain(re.search(r'item-description[^>]*>([\s\S]*?)</p>', item).group(1))
            if re.search(r"traditional term|traditional speciality", desc, re.I):
                continue
            href = re.search(r'href="(/protected-food-drink-names/[^"]+)"', item).group(1)
            name = plain(re.search(r'href="[^"]+">([\s\S]*?)</a>', item).group(1))
            if href in seen:
                continue
            seen.add(href)
            dated = re.search(r'<time datetime="(\d{4}-\d{2}-\d{2})"', item)
            low = name.lower()
            if re.search(r"spirit", desc, re.I):
                category = "spirit"
            elif re.search(r"\bwine\b", desc, re.I):
                category = "wine"
            elif re.search(r"oyster|salmon|mussel|cockle|crab", low):
                category = "fish"
            elif re.search(r"potato|leek|carrot|cabbage", low):
                category = "vegetable"
            elif re.search(r"cream|butter|yoghurt|yogurt", low):
                category = "dairy"
            elif re.search(r"\blamb\b|\bbeef\b|mutton|venison|\bpork\b", low):
                category = "meat"
            else:
                category = classify(name)
            gi_type = "PDO" if re.search(r"\bPDO\b|designation of origin", desc, re.I) else "PGI"
            if re.search(r"spirit", desc, re.I):
                gi_type = "GI"
            rows.append(
                rec(
                    id="GB-" + href.rstrip("/").split("/")[-1][:80],
                    names=[name],
                    category=category,
                    source="defra",
                    continent="europe",
                    countries=["gb"],
                    gi_type=gi_type,
                    product_class=desc,
                    registration_date=dated.group(1) if dated else "",
                    extract_status="no_document",
                    text_language="en",
                    text_source=(
                        "Defra register of UK-origin protected names. "
                        "The product specification linked from each page was not copied."
                    ),
                    source_url="https://www.gov.uk/protected-food-drink-names?country_of_origin=united-kingdom&status=registered",
                    detail_url="https://www.gov.uk" + href,
                )
            )
    return rows


RU_FOOD = re.compile(
    r"сыр|м[её]д|вин[оа]|водк|пиво|масл|рыб|икр|мяс|баранин|оленин|хлеб|чай|соль|"
    r"яблок|томат|арбуз|картофел|клубник|земляник|молок|сметан|творог|колбас|"
    r"пряник|шоколад|чипсы|квас|лимонад|коньяк|бренди|настой|бальзам|ягод|орех|"
    r"сельд|нерк|осетр|вобл|сиг|хмель|морожен|казы|блины|блин |яйц|меренг|"
    r"ковриж|крендел|фиточа|черешн|морошк|шницел|смокв|жимолост|улитк|"
    r"варень|пастил|зефир|мармелад|конфет|пирог|печень|форел|омул|краб|"
    r"иван-чай|наливк|ликер|халв|лаваш|пельмен|ветчин|кумыс|кефир",
    re.I,
)
RU_HARD = re.compile(
    r"игруш|керамик|фарфор|кружев|вышивк|роспис|платок|шаль|вален|гранит|мрамор|"
    r"цемент|мебел|костюм|кукл|домбр|гусл|баян|гармон|мыло|хрустал|пухов|"
    r"минеральн|родник|нарзан|кирпич|шерст|сажен|головн|песок|бентонит|палас|"
    r"носк|колокол|бриллиант|хомус|игил|эгил|грязь|грез|ложк|лошад|обув|"
    r"узорн.*кож|сапог",
    re.I,
)
RU_FOREIGN = re.compile(
    r"мелитополь|korean|고려|parmigiano|gorgonzola|prosecco|champagne|\bpisco\b|tequila|scotch",
    re.I,
)


def russia_category(text: str) -> str:
    low = text.lower()
    if re.search(r"водк|коньяк|бренди|настой|бальзам|ликер|наливк|виски", low):
        return "spirit"
    if re.search(r"пиво", low):
        return "beer"
    if re.search(r"вино|игрист", low) and "виноград" not in low:
        return "wine"
    if re.search(r"чай", low):
        return "tea"
    if re.search(r"м[её]д", low):
        return "honey"
    if re.search(r"творог|молок|сметан|кефир", low):
        return "dairy"
    if re.search(r"сыр(?!о)|брынз", low):
        return "cheese"
    if re.search(r"\bсоль\b|соль ", low):
        return "salt"
    if re.search(r"масл", low):
        return "oil"
    if re.search(r"рыб|икр|нерк|сельд|осетр|улитк|краб|кревет|форел|омул|сиг|вобл", low):
        return "fish"
    if re.search(r"мяс|баранин|оленин|шницел|говядин|свинин|колбас|ветчин", low):
        return "meat"
    if re.search(r"хлеб|блин|пряник|ковриж|крендел|меренг|смокв|шоколад|чипс|печень|варень|пастил|зефир|мармелад|конфет|пирог", low):
        return "bakery"
    if re.search(r"ягод|черешн|малин|морошк|жимолост|яблок|арбуз|виноград|слив|вишн|груш|смородин", low):
        return "fruit"
    return "other_food"


def russia() -> list[dict]:
    page = (ROOT / "ru_gi.html").read_text(encoding="utf-8", errors="replace")
    rows = []
    seen = set()
    for tr in re.findall(r"<tr>([\s\S]*?)</tr>", page):
        cells = re.findall(r"<td[\s\S]*?</td>", tr)
        if len(cells) < 3:
            continue
        href = re.search(r'href="([^"]+\.pdf)"', cells[0])
        number_match = re.search(r"/(\d+)\.pdf", href.group(1)) if href else None
        if number_match is None:
            number_match = re.search(r"№\s*([\d\s]+)", plain(cells[0]))
            number = re.sub(r"\s+", "", number_match.group(1)) if number_match else ""
        else:
            number = number_match.group(1)
        if not number or number in seen:
            continue
        head = plain(html.unescape(cells[0]))
        kind = "GI" if re.search(r"\bГУ\b", head) else "AO"
        name = re.sub(r"^№\s*[\d\s]+", "", head)
        name = re.sub(r"\b(ГУ|НМПТ)\b", "", name).strip(" -")
        product = plain(html.unescape(cells[2]))
        blob = f"{name} {product}"
        if RU_FOREIGN.search(blob):
            continue
        if not RU_FOOD.search(blob) or (RU_HARD.search(blob) and not RU_FOOD.search(product + " " + name)):
            continue
        if RU_HARD.search(blob) and not RU_FOOD.search(blob):
            continue
        seen.add(number)
        dated = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", plain(cells[1]))
        registered = f"{dated.group(3)}-{dated.group(2)}-{dated.group(1)}" if dated else ""
        detail = href.group(1) if href else ""
        if detail.startswith("/"):
            detail = "https://rospatent.gov.ru" + detail
        rows.append(
            rec(
                id=f"RU-{number}",
                names=[name],
                category=russia_category(blob),
                source="rospatent",
                continent="europe",
                countries=["ru"],
                gi_type=kind,
                product_class=product,
                registration_date=registered,
                geographical_area=name,
                extract_status="partial",
                text_language="ru",
                text_source=(
                    "Роспатент, полный список зарегистрированных географических указаний "
                    "и наименований места происхождения товаров. Файл свидетельства не разбирался."
                ),
                source_url="https://rospatent.gov.ru/ru/sourses/regional-brands/registered",
                detail_url=detail,
            )
        )
    return rows


UKRAINE = [
    ("2", "Сонячна долина", "2007-03-15", "wine", "Десертне марочне вино"),
    ("7", "Новий Світ", "2009-09-10", "wine", "Вина ігристі"),
    ("13", "Золота балка", "2011-09-26", "wine", "Вина, вина ігристі"),
    ("14", "Таврія", "2011-09-26", "wine", "Вино, коньяк України"),
    ("15", "Меганом", "2011-09-26", "wine", "Вино"),
    ("16", "Балаклава", "2011-12-26", "wine", "Вина, вина ігристі"),
    ("20", "Магарач", "2013-07-25", "wine", "Вино"),
    ("3117", "Гуцульська овеча бриндзя", "2019-11-11", "cheese", "Сир"),
    ("3118", "Гуцульська коров’яча бринза", "2020-10-12", "cheese", "Сир"),
    ("3119", "Мелітопольська черешня", "2020-10-12", "fruit", "Черешня"),
    ("3125", "Шабаг", "2023-12-20", "wine", "Вино (тихе вино), вино ігристе"),
    ("3126", "Аша-Абаг", "2023-12-20", "wine", "Вино, вино ігристе, вино якісне ігристе"),
    ("3127", "Придунайська Бессарабія", "2023-12-20", "wine", "Вино (вино тихе), ігристе вино"),
    ("3128", "Ялпуг", "2023-12-20", "wine", "Вино (вино тихе)"),
    ("3129", "Закарпаття/Закарпатське вино", "2024-05-29", "wine", "Вино (вино тихе)"),
    ("3130", "Херсонський кавун", "2024-07-24", "fruit", "Кавун"),
    ("3131", "Мед Закарпаття/Закарпатський мед", "2024-07-24", "honey", "Мед"),
    ("3132", "Долина Фрумушика", "2024-07-24", "wine", "Вино (вино тихе)"),
    ("3133", "М’ясо баранини Фрумушика/Баранина Фрумушика", "2024-07-24", "meat", "Баранина"),
    ("3134", "Мед степовий Фрумушика/Frumushika steppe honey", "2025-09-03", "honey", "Мед (мед натуральний)"),
]


def ukraine() -> list[dict]:
    rows = []
    for number, name, registered, category, product in UKRAINE:
        rows.append(
            rec(
                id=f"UA-{number}",
                names=[part.strip() for part in name.split("/")],
                category=category,
                source="nipo-ua",
                continent="europe",
                countries=["ua"],
                gi_type="GI",
                product_class=product,
                registration_date=registered,
                geographical_area=name.split("/")[0],
                extract_status="partial",
                text_language="uk",
                text_source=(
                    "Реєстр географічних зазначень УКРНОІВІ. Мінеральні води, ремесла "
                    "та іноземні назви, які Україна охороняє за угодою, не включені. Специфікацію не розбирали."
                ),
                source_url="https://nipo.gov.ua/reiestr-heohrafichnykh-zaznachen/",
            )
        )
    return rows


BOLIVIA = [
    ("SINGANI", "Singani", "1992-05-04", "spirit", "Aguardiente obtenido por la destilación de vinos naturales de uva fresca", "Ley N° 1334 del 4 de mayo de 1992"),
    ("QUINUA-ALTIPLANO", "Quinua Real del Altiplano Sur de Bolivia", "2002-07-23", "other_food", "Quinua", "Declaración de Protección Nro. 018/2002"),
    ("QUINUA-LIPEZ", "Quinua Real de Lipez", "2009-11-25", "other_food", "Quinua", "Declaración de Protección PI/DO/N°02/2009"),
    ("AJI", "Ají Chuquisaqueño", "2013-12-09", "spice", "Ají", "Declaración de Protección N° PI/DO Nro. 03/2013"),
    ("CINTI", "Valle de Cinti", "2014-04-20", "wine", "Indicación geográfica", "Declaración de Protección PI/DI/N° 01/2014"),
    ("CACAO-YURACARE", "Cacao Nativo Yuracaré", "", "fruit", "Cacao", "Resolución Administrativa N° 7290/2025"),
]


def bolivia() -> list[dict]:
    rows = []
    for code, name, registered, category, product, instrument in BOLIVIA:
        method = product if code == "SINGANI" else ""
        rows.append(
            rec(
                id=f"BO-{code}",
                names=[name],
                category=category,
                source="senapi-bo",
                continent="south-america",
                countries=["bo"],
                gi_type="AO" if code != "CINTI" else "GI",
                product_class=product,
                registration_date=registered,
                geographical_area=name,
                method=method,
                extract_status="partial",
                text_language="es",
                text_source=f"SENAPI, denominaciones de origen. {instrument}. El área delimitada no está en esta página.",
                source_url="https://www.senapi.gob.bo/denominaciones-de-origen",
            )
        )
    return rows


def armenia() -> list[dict]:
    return [
        rec(
            id="AM-SEVAN-TROUT",
            names=["Sevan Trout"],
            category="fish",
            source="aipa",
            continent="asia",
            countries=["am"],
            gi_type="AO",
            product_class="Sevan trout",
            geographical_area="Sevan Trout",
            extract_status="partial",
            text_language="en",
            text_source=(
                "Intellectual Property Agency of Armenia, appellations of origin. "
                "Georgian wine names and Parmigiano Reggiano on the same pages are foreign registrations and were not copied. "
                "The specification PDF was not parsed."
            ),
            source_url="https://karavarum.aipa.am/en/AppReg/",
            detail_url="https://karavarum.aipa.am/u_files/file/GI/SevanTroutENGNew.pdf",
        )
    ]


MOROCCO = [
    ("001", "2010-02-25", "IG", "Argane", "Huile d'argan", "oil"),
    ("002", "2010-02-25", "AO", "Huile d'olive Tyout Chiadma", "Huile d'olive", "olive_oil"),
    ("003", "2010-10-06", "AO", "Safran de Taliouine", "Safran", "spice"),
    ("004", "2010-10-06", "IG", "Dattes Majhoul de Tafilalet", "Datte", "fruit"),
    ("005", "2010-10-06", "IG", "Clémentine de Berkane", "Clémentine", "fruit"),
    ("006", "2011-11-03", "IG", "Grenade Sefri Ouled Abdellah", "Grenade", "fruit"),
    ("007", "2011-11-03", "IG", "Viande Agneau Béni Guil", "Viande", "meat"),
    ("009", "2011-11-03", "IG", "Figue de Barbarie d'Ait Bâamrane", "Figue de Barbarie", "fruit"),
    ("010", "2011-11-03", "IG", "Fromage de Chèvre Chefchaouen", "Fromage", "cheese"),
    ("011", "2012-12-19", "IG", "Miel d'Euphorbe Tadla Azilal", "Miel", "honey"),
    ("012", "2012-12-19", "IG", "Amande de Tafraout", "Amande", "nut"),
    ("013", "2012-12-19", "IG", "Dattes Boufeggous", "Datte", "fruit"),
    ("014", "2012-12-19", "IG", "Dattes Aziza Bouzid de Figuig", "Dattes", "fruit"),
    ("015", "2014-02-07", "IG", "Pomme de Midelt", "Pomme", "fruit"),
    ("016", "2014-02-07", "IG", "Nèfles de Zegzel", "Nèfle", "fruit"),
    ("017", "2014-02-07", "IG", "Dattes Bouittob de Tata", "Dattes", "fruit"),
    ("018", "2014-02-07", "IG", "Miel d'Arbousier Jbal My Abdessalam", "Miel", "honey"),
    ("019", "2014-02-07", "IG", "Keskes Khoumassi ou Keskes Moukhamess", "Couscous", "other_food"),
    ("020", "2014-02-07", "IG", "Huile d'Olive Vierge Extra Ouezzane", "Huile d'olive", "olive_oil"),
    ("021", "2015-07-01", "IG", "Noix d'Azilal", "Noix", "nut"),
    ("022", "2015-07-01", "IG", "Câpres de Safi", "Câpre", "vegetable"),
    ("023", "2015-07-01", "IG", "Dattes Jihel de Drâa", "Datte", "fruit"),
    ("024", "2015-07-01", "AO", "Huile d'Olive Vierge Extra Aghmat Aylane", "Huile d'olive", "olive_oil"),
    ("026", "2015-07-01", "IG", "Raisin Doukkali", "Raisin", "fruit"),
    ("027", "2015-11-05", "IG", "Amandes du Rif", "Amande", "nut"),
    ("029", "2015-11-05", "IG", "Figue sèche Nabout de Taounate", "Figue", "fruit"),
    ("030", "2015-11-05", "IG", "Lentille de Zaer", "Lentille", "pulse"),
    ("031", "2015-11-05", "IG", "Miel d'Euphorbe du Sahara", "Miel", "honey"),
    ("032", "2015-11-05", "IG", "Huile d'olive Outat El Haj", "Huile d'olive", "olive_oil"),
    ("033", "2015-11-05", "IG", "Huile d'olive de Tafersite", "Huile d'olive", "olive_oil"),
    ("034", "2016-10-04", "IG", "Coing Oued El Maleh", "Coing", "fruit"),
    ("035", "2016-10-04", "IG", "Feuilles Séchées du Romarin de l'Oriental", "Feuilles", "spice"),
    ("038", "2017-06-20", "IG", "Cumin Beldi de Rhamna", "Cumin", "spice"),
    ("039", "2017-06-20", "IG", "Amandes d'Amellago-Assoul", "Amande", "nut"),
    ("040", "2017-06-20", "IG", "Figue de Barbarie Dellahia d'Al-Hoceima", "Figue de Barbarie", "fruit"),
    ("041", "2017-06-20", "IG", "Amande d'Aknoul", "Amande", "nut"),
    ("042", "2017-06-20", "IG", "Huile d'Olive de Sefrou", "Huile d'olive", "olive_oil"),
    ("043", "2017-06-20", "IG", "Lait de Chamelle du Sahara", "Lait", "dairy"),
    ("044", "2018-05-15", "IG", "Miel de Zendaz du Massif Bouiblane", "Miel", "honey"),
    ("045", "2018-05-15", "IG", "Huile d'Olive de Zerhoune", "Huile d'olive", "olive_oil"),
    ("046", "2018-05-15", "IG", "Huile d'Olive d'Ait Attab", "Huile d'olive", "olive_oil"),
    ("047", "2018-05-15", "IG", "Miel de Thym de Souss Massa", "Miel", "honey"),
    ("048", "2018-05-15", "IG", "Dattes Outoukdim de Toudgha Tinghir", "Dattes", "fruit"),
    ("049", "2019-12-24", "IG", "Huile d'Olive Lemta Fès", "Huile d'olive", "olive_oil"),
    ("050", "2019-12-24", "IG", "Miel d'Euphorbe de Souss Massa", "Miel", "honey"),
    ("051", "2019-12-24", "IG", "Miel du Romarin de l'Oriental", "Miel", "honey"),
    ("052", "2019-12-24", "IG", "Dattes Bousthammi noire de Draa", "Dattes", "fruit"),
    ("053", "2019-12-24", "IG", "Piment Fort Zenatya", "Piment", "spice"),
    ("054", "2019-12-24", "IG", "Huile d'Olive d'Amizmiz", "Huile d'olive", "olive_oil"),
    ("055", "2019-12-24", "IG", "Huile d'Olive Dir Béni Mellal", "Huile d'olive", "olive_oil"),
    ("056", "2019-12-24", "AO", "Eau de rose de Kelaat M'gouna-Dadès", "Eau de rose", "other_food"),
    ("057", "2021-07-06", "IG", "Agneau de Bejaad", "Agneau", "meat"),
    ("058", "2021-07-06", "IG", "Dattes Assiane de Figuig", "Dattes", "fruit"),
    ("059", "2021-07-06", "IG", "Figue Ouled Frej", "Figue", "fruit"),
    ("060", "2021-07-06", "IG", "Huile d'Olive Ziz Guir", "Huile d'olive", "olive_oil"),
    ("061", "2021-07-06", "IG", "Noix de l'Atlas Haouz Marrakech", "Noix", "nut"),
    ("062", "2021-07-06", "IG", "Pomme du Haouz", "Pomme", "fruit"),
    ("063", "2021-07-06", "IG", "Pomme d'Ifrane", "Pomme", "fruit"),
    ("064", "2022-02-21", "IG", "Abricot de Midelt", "Abricot", "fruit"),
    ("065", "2022-02-21", "IG", "Chevreau de l'Atlas", "Chevreau", "meat"),
    ("067", "2022-02-21", "IG", "Huile d'olive Tadiynit Nador", "Huile d'olive", "olive_oil"),
    ("068", "2023-11-02", "IG", "Cumin El Mangoub", "Cumin", "spice"),
    ("069", "2023-11-02", "IG", "Menthe Lbrouje", "Menthe", "spice"),
    ("070", "2023-11-02", "IG", "Huile d'Olive Oasis Skoura", "Huile d'olive", "olive_oil"),
    ("071", "2023-11-02", "IG", "Figue séchée El Quoti Labiad Ouezzane", "Figue", "fruit"),
    ("072", "2023-11-02", "IG", "Huile d'Olive Guerrouane", "Huile d'olive", "olive_oil"),
    ("073", "2023-11-02", "IG", "Huile d'Olive Essaouira Mogador", "Huile d'olive", "olive_oil"),
]


def morocco() -> list[dict]:
    rows = []
    for number, registered, kind, name, product, category in MOROCCO:
        rows.append(
            rec(
                id=f"MA-{number}",
                names=[name],
                category=category,
                source="ompic",
                continent="africa",
                countries=["ma"],
                gi_type=kind,
                product_class=product,
                registration_date=registered,
                geographical_area=name,
                extract_status="partial",
                text_language="fr",
                text_source=(
                    "OMPIC, Registre national des indications géographiques et appellations d'origine. "
                    "Le henné, les huiles essentielles et la rose coupée ne sont pas repris. "
                    "Le cahier des charges n'est pas dans le registre."
                ),
                source_url="http://www.ompic.ma/sites/default/files/Registre%20National%20IG-AO.pdf",
            )
        )
    return rows


ECUADOR = [
    ("CACAO-ARRIBA", "Cacao Arriba", "fruit"),
    ("CAFE-GALAPAGOS", "Café de Galápagos", "coffee"),
    ("MANI-TRANSKUTUKU", "Maní de Transkutukú", "nut"),
    ("PITAHAYA-PALORA", "Pitahaya Amazónica de Palora", "fruit"),
]


def ecuador() -> list[dict]:
    rows = []
    for code, name, category in ECUADOR:
        rows.append(
            rec(
                id=f"EC-{code}",
                names=[name],
                category=category,
                source="senadi",
                continent="south-america",
                countries=["ec"],
                gi_type="AO",
                product_class=name,
                geographical_area=name,
                extract_status="no_document",
                text_language="es",
                text_source=(
                    "SENADI: Ecuador tiene cinco denominaciones de origen protegidas. "
                    "Sombrero de Montecristi es un sombrero y no se incluye. "
                    "La página no trae la zona delimitada ni el pliego."
                ),
                source_url="https://www.derechosintelectuales.gob.ec/denominacion-de-origen/",
            )
        )
    return rows


URUGUAY = [
    "Bella Unión", "Atlántida", "Canelón Chico", "Canelones", "Carmelo", "Carpinteria",
    "Cerro Carmelo", "Cerro Chapeu", "Constancia", "El Carmen", "Garzón", "José Ignacio",
    "Juanico", "La Caballada", "La Cruz", "La Puebla", "Las Brujas", "Las Violetas",
    "Lomas De La Paloma", "Los Cerrillos", "Los Cerros De San Juan", "Manga", "Paso Cuello",
    "Progreso", "Rincón De Olmos", "Rincón del Colorado", "San José", "Santos Lugares",
    "Sauce", "Sierra de la Ballena", "Sierra de Mahoma", "Suarez", "Villa Del Carmen",
]


def uruguay() -> list[dict]:
    rows = []
    for name in URUGUAY:
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        rows.append(
            rec(
                id=f"UY-{slug}"[:80],
                names=[name],
                category="wine",
                source="mrree-uy",
                continent="south-america",
                countries=["uy"],
                gi_type="GI",
                product_class="Wines",
                geographical_area=name,
                extract_status="partial",
                text_language="es",
                text_source=(
                    "Anexo de indicaciones geográficas publicado por el Ministerio de Relaciones Exteriores de Uruguay. "
                    "Los nombres marcados como procedimiento anterior al registro del Decreto 283/93 no se incluyen. "
                    "El anexo no trae el límite parcelario ni el método de elaboración."
                ),
                source_url="https://www.gub.uy/ministerio-relaciones-exteriores/sites/ministerio-relaciones-exteriores/files/inline-files/09%202%20Propiedad%20Intelectual%20-%20Anexo%20sobre%20Incicaciones%20Geogr%C3%A1ficas.pdf",
            )
        )
    return rows


MALAYSIA = [
    ("Sarawak Pepper", "spice"),
    ("Sabah Tea", "tea"),
    ("Borneo Virgin Coconut Oil", "oil"),
    ("Tenom Coffee", "coffee"),
    ("Sabah Seaweed", "other_food"),
    ("Bario Rice", "rice"),
    ("Buah Limau Bali Sungai Gedung", "fruit"),
    ("Sarawak Beras Biris", "rice"),
    ("Sarawak Beras Bajong", "rice"),
    ("Kuih Lidah Kampung Berundong Papar", "bakery"),
    ("Tambunan Ginger", "spice"),
    ("Sarawak Sour Eggplant", "vegetable"),
    ("Sarawak Layered Cake", "bakery"),
    ("Sarawak Dabai", "fruit"),
    ("Langkawi Cheese", "cheese"),
    ("Mangga Harumanis Perlis", "fruit"),
    ("Belacan Bintulu", "other_food"),
    ("Umai Sarawak", "fish"),
    ("Biskut Dan San Sungai Lembing", "bakery"),
    ("Kacang Goreng Sempalit", "nut"),
    ("Durian Nyekak Sarawak", "fruit"),
    ("Ikan Terubok Mulut Besar Sarawak", "fish"),
    ("Halia Bentong", "spice"),
    ("Kayu Manis Keningau", "spice"),
    ("Tuhau Tambunan", "other_food"),
    ("Keropok Losong", "other_food"),
    ("Keropok Lekor Terengganu", "other_food"),
    ("Nasi Dagang Terengganu", "other_food"),
    ("Malaysia Durian Musang King", "fruit"),
    ("Belacan Sibuti", "other_food"),
    ("Buah Tarap, Sibuti (Buah Lomak)", "fruit"),
    ("Daun Sabong, Sibuti (Daun Bagok)", "vegetable"),
    ("Timun Dayak Sibuti", "vegetable"),
    ("Sarawak Midin", "vegetable"),
    ("Ikan Puput Sarawak", "fish"),
    ("Sarawak Tapioca", "other_food"),
    ("Sarawak Sago", "other_food"),
    ("Durian Balik Pulau", "fruit"),
    ("Anggur Tasik Beris", "fruit"),
    ("Asam Pedas Melaka", "other_food"),
    ("Dodol Melaka", "bakery"),
    ("Tawau Koko", "other_food"),
    ("Ikan Tahai Lawas", "fish"),
    ("Pala Balik Pulau", "spice"),
    ("Penjaram Kota Belud", "bakery"),
    ("Kolupis Sabah", "bakery"),
    ("Madu Kelulut Lundu", "honey"),
    ("Bosou Sabah", "other_food"),
    ("Ikan Patin Temerloh", "fish"),
]


def malaysia() -> list[dict]:
    rows = []
    for name, category in MALAYSIA:
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        rows.append(
            rec(
                id=f"MY-{slug}"[:80],
                names=[name],
                category=category,
                source="myipo",
                continent="asia",
                countries=["my"],
                gi_type="GI",
                product_class=name,
                geographical_area=name,
                extract_status="partial",
                text_language="en",
                text_source=(
                    "MyIPO list of registered geographical indications, as published through February 2021. "
                    "Handicrafts and foreign names on that list are not included. "
                    "The list has no delimited area and no production method. Later registrations are not on this page."
                ),
                source_url="https://www.myipo.gov.my/en/geographical_indications_statistic_2021/",
            )
        )
    return rows


NORWAY = [
    ("Badsturøkt kjøtt på namdalsk vis", "meat", "GI"),
    ("Eplejuice frå Hardanger", "other_food", "PGI"),
    ("Fenalår fra Norge", "meat", "GI"),
    ("Festsodd fra Trøndelag", "other_food", "GI"),
    ("Fjellam frå Ryfylke", "meat", "GI"),
    ("Fjellmandel fra Oppdal", "vegetable", "GI"),
    ("Gamalost frå Vik", "cheese", "GI"),
    ("Gulløye fra Nord-Norge", "vegetable", "GI"),
    ("Hardangerplommer", "fruit", "GI"),
    ("Hardangereple", "fruit", "GI"),
    ("Hardangermoreller", "fruit", "GI"),
    ("Hardangerpærer", "fruit", "GI"),
    ("Høgfjellslam fra Nord-Gudbrandsdal", "meat", "GI"),
    ("Ishavsrøye Vesterålen", "fish", "GI"),
    ("Kurv frå Valdres", "charcuterie", "GI"),
    ("Kvitsøylam", "meat", "GI"),
    ("Lofotlam", "meat", "GI"),
    ("Lyngenlam", "meat", "GI"),
    ("Målselvnepe fra Nord-Norge", "vegetable", "GI"),
    ("Økologisk Tjukkmjølk fra Røros", "dairy", "GI"),
    ("Pinnekjøtt fra Norge", "meat", "GI"),
    ("Rakfisk fra Valdres", "fish", "GI"),
    ("Rein fra Jotunheimen", "meat", "PGI"),
    ("Ringerikserter", "pulse", "GI"),
    ("Ringerikspotet", "vegetable", "GI"),
    ("Setersmør", "dairy", "GI"),
    ("Sider frå Hardanger", "wine", "GI"),
    ("Sider frå Sogn", "wine", "GI"),
    ("Skjenning", "bakery", "GI"),
    ("Skjørost fra Røros-traktene", "cheese", "GI"),
    ("Småmat", "other_food", "GI"),
    ("Telemarksepler", "fruit", "GI"),
    ("Telemarksmoreller", "fruit", "GI"),
    ("Telemarksplommer", "fruit", "GI"),
    ("Tørrfisk fra Lofoten", "fish", "GI"),
    ("Villsau frå Norskekysten", "meat", "GI"),
]


BANGLADESH = [
    ("Ilish of Bangladesh", "fish"),
    ("Khirsapat Mango of Chapainawabganj", "fruit"),
    ("Kalijira Rice of Bangladesh", "rice"),
    ("Kataribhog Rice of Dinajpur", "rice"),
    ("Ashwina Mango of Chapainawabganj", "fruit"),
    ("Bagda Chingri of Bangladesh", "fish"),
    ("Fazli Mango of Rajshahi-Chapainawabganj", "fruit"),
    ("Bogurar Doi", "dairy"),
    ("Tulshi-Mala Rice of Sherpur", "rice"),
    ("Langra-Mango of Chapainawabganj", "fruit"),
    ("Kachagolla of Natore", "bakery"),
    ("Black Bengal Goat of Bangladesh", "meat"),
    ("Porabari Chomchom", "bakery"),
    ("Rasmalai of Cumilla", "bakery"),
    ("Tiler Khaja of Kushtia", "bakery"),
    ("Haribhanga mango of Rangpur", "fruit"),
    ("Muktagacha Monda", "bakery"),
    ("Jessore Molasses", "other_food"),
    ("Amrita Sagar Banana Narsingdi", "fruit"),
    ("Sweet Betel Leaf of Rajshahi", "other_food"),
    ("Rosogolla, Gopalganj", "bakery"),
    ("Lotkon of Narsingdi", "fruit"),
    ("Pineapple of Madhupur", "fruit"),
    ("Bhola Buffalo-milk Raw Curd", "dairy"),
    ("Hajrapuri Litchi of Magura", "fruit"),
    ("Chhanamukhi of Brahmanbaria", "bakery"),
    ("Honey of Sundarbans", "honey"),
    ("Chanar Payesh of Sherpur", "bakery"),
    ("Jackfruit of Gazipur", "fruit"),
    ("Rata Boro Rice of Kishoreganj", "rice"),
    ("Ponir of Oshtogram", "cheese"),
    ("Amra of Barishal", "fruit"),
    ("Bedana Litchi of Dinajpur", "fruit"),
    ("Patkheer of Munshiganj", "bakery"),
    ("Nak Fazli mango of Naogaon", "fruit"),
    ("Mehersagar Banana of Meherpur", "fruit"),
    ("Balish Misti of Netrokona", "bakery"),
    ("Lal Chini of Fulbaria", "rice"),
    ("Himsagar Mango of Meherpur", "fruit"),
]


def bangladesh() -> list[dict]:
    rows = []
    for name, category in BANGLADESH:
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        rows.append(
            rec(
                id=f"BD-{slug}"[:80],
                names=[name],
                category=category,
                source="btp-bd",
                continent="asia",
                countries=["bd"],
                gi_type="GI",
                product_class=name,
                geographical_area=name,
                extract_status="partial",
                text_language="en",
                text_source=(
                    "Bangladesh Trade Portal, Ministry of Commerce: 60 geographical indication products. "
                    "Textiles, mats, clay, jute, jewellery, agarwood and the Jamurki sandesh entry, "
                    "which says the name is seeking registration, are not included. "
                    "The product specification is not on this page."
                ),
                source_url="https://www.bangladeshtradeportal.gov.bd/index.php?id=1529&r=site%2Fdisplay",
            )
        )
    return rows


CENTRAL_AMERICA = [
    ("sv", "CAFE-APANECA", "Café Apaneca-Ilamapetec", "coffee"),
    ("hn", "CAFE-MARCALA", "Café Marcala", "coffee"),
    ("hn", "CAFE-OCCIDENTE", "Cafés del Occidente Hondureño", "coffee"),
    ("hn", "WESTERN-COFFEE", "Honduras Western Coffee", "coffee"),
    ("hn", "CAFE-CAMAPARA", "Café Camapara", "coffee"),
    ("hn", "CAFE-CAGUAL", "Café Cagual", "coffee"),
    ("hn", "CAFE-CONGOLON", "Café Congolon", "coffee"),
    ("hn", "CAFE-ERAPUCA", "Café Erapuca", "coffee"),
    ("hn", "CAFE-GUISAYOTE", "Café Guisayote", "coffee"),
]


def central_america() -> list[dict]:
    rows = []
    for country, code, name, category in CENTRAL_AMERICA:
        rows.append(
            rec(
                id=f"{country.upper()}-{code}",
                names=[name],
                category=category,
                source="comex-cr",
                continent="north-america",
                countries=[country],
                gi_type="GI",
                product_class=name,
                geographical_area=name,
                extract_status="partial",
                text_language="es",
                text_source=(
                    "Anexo 16.19(a) publicado por el Ministerio de Comercio Exterior de Costa Rica. "
                    "Banano de Costa Rica, Café de Nicaragua y Queso Chontaleño figuran sujetos al artículo 16.19.5 y no se incluyen. "
                    "Café Antigua y Ron de Guatemala ya están en el registro de la Unión Europea. "
                    "El anexo no trae el límite ni el método."
                ),
                source_url="https://www.comex.go.cr/media/5489/01_anexo-1619-a-indicaciones-geograficas-y-denominaciones-de-orgien-de-centroamerica.pdf",
            )
        )
    return rows


def pakistan() -> list[dict]:
    return [
        rec(
            id="PK-SINDHRI-MANGO",
            names=["Sindhri Mango"],
            category="fruit",
            source="ipo-pk",
            continent="asia",
            countries=["pk"],
            gi_type="GI",
            product_class="mango",
            geographical_area="Sindhri Mango",
            extract_status="no_document",
            text_language="en",
            text_source=(
                "IPO Pakistan states that Sindhri Mango is registered as a geographical indication. "
                "The page does not give the delimited area or the specification. "
                "The examples on the same page are not treated as the register."
            ),
            source_url="https://www.ipo.gov.pk/",
        )
    ]


def norway() -> list[dict]:
    rows = []
    for name, category, kind in NORWAY:
        names = [name]
        if name == "Eplejuice frå Hardanger":
            names.append("Eplemost frå Hardanger")
        if name == "Setersmør":
            names.append("Stølssmør")
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        rows.append(
            rec(
                id=f"NO-{slug}"[:80],
                names=names,
                category=category,
                source="norskmat",
                continent="europe",
                countries=["no"],
                gi_type=kind,
                product_class=name,
                geographical_area=name,
                extract_status="partial",
                text_language="no",
                text_source=(
                    "Stiftelsen Norsk Mat, godkjente produkter. "
                    "Italienske navn på den samme siden er ikke tatt med. "
                    "Produktforskriften er ikke kopiert. "
                    "Sidene sier beskyttet geografisk betegnelse for Eplejuice frå Hardanger og Rein fra Jotunheimen; "
                    "de øvrige navnene står uten type på produktsiden."
                ),
                source_url="https://www.beskyttedebetegnelser.no/godkjente-produkter/",
            )
        )
    return rows


SERBIA = [
    ("3", "Говеђа ужичка пршута", "meat"),
    ("4", "Свињска ужичка пршута", "meat"),
    ("5", "Ужичка сланина", "meat"),
    ("6", "Сремски кулен", "charcuterie"),
    ("7", "Сремска домаћа кобасица", "charcuterie"),
    ("8", "Сремска салама", "charcuterie"),
    ("9", "Пожаревачка кобасица", "charcuterie"),
    ("10", "Ртањски чај", "tea"),
    ("11", "Кривовирски качкаваљ", "cheese"),
    ("12", "Хомољски овчији сир", "cheese"),
    ("13", "Хомољски козји сир", "cheese"),
    ("14", "Хомољски крављи сир", "cheese"),
    ("15", "Банатски ризлинг", "wine"),
    ("16", "Јагодинска ружица", "wine"),
    ("17", "Вршачко шампион пиво", "beer"),
    ("23", "Косово поље", "wine"),
    ("24", "Косовско вино", "wine"),
    ("25", "Призрен", "wine"),
    ("26", "Метохија", "wine"),
    ("27", "Кладовски кавијар", "fish"),
    ("29", "Апатинско јелен пиво", "beer"),
    ("41", "Бисерно острво, мускат крокан", "wine"),
    ("44", "Петровска клобаса", "charcuterie"),
    ("45", "Лесковачко роштиљ месо", "meat"),
    ("46", "Ваљевски дуван чварци", "meat"),
    ("47", "Бермет", "wine"),
    ("48", "Сврљишки качкаваљ", "cheese"),
    ("49", "Карловачки ризлинг", "wine"),
    ("50", "Футошки свежи и кисели купус", "vegetable"),
    ("51", "Хомољски мед", "honey"),
    ("52", "Ариљска малина", "fruit"),
    ("53", "Сврљишки белмуж", "other_food"),
    ("55", "Старопланински качкаваљ", "cheese"),
    ("56", "Лесковачки домаћи ајвар", "vegetable"),
    ("57", "Фрушкогорски липов мед", "honey"),
    ("58", "Качерски мед", "honey"),
    ("59", "Сјенички овчији сир", "cheese"),
    ("60", "Сјеничка јагњетина", "meat"),
    ("61", "Пиротски качкаваљ од крављег млека", "cheese"),
    ("62", "Сомборски сир", "cheese"),
    ("63", "Ечански шаран", "fish"),
    ("64", "Златарски сир", "cheese"),
    ("65", "Сјенички крављи сир", "cheese"),
    ("66", "Лемешки кулен", "charcuterie"),
    ("67", "Вршачка шунка", "ham"),
    ("68", "Врбички бели лук", "vegetable"),
    ("69", "Ђердапски мед", "honey"),
    ("70", "Облачинка из Облачине", "fruit"),
    ("72", "Сврљишки крављи сир", "cheese"),
    ("73", "Бегечка шаргарепа", "vegetable"),
    ("74", "Власински мед", "honey"),
    ("75", "Сјеничка стеља", "meat"),
    ("76", "Ивањички кромпир", "vegetable"),
    ("77", "Лесковачка спржа", "meat"),
    ("80", "Делиблатски мед", "honey"),
    ("81", "Пиротска пеглана кобасица", "charcuterie"),
    ("82", "Ртањски мед", "honey"),
    ("83", "Лужничка вурда", "cheese"),
    ("84", "Мед са Таре", "honey"),
    ("85", "Лесковачка љутеница", "vegetable"),
    ("87", "Старопланински мед", "honey"),
]


def serbia() -> list[dict]:
    rows = []
    for number, name, category in SERBIA:
        names = [name]
        if number == "23":
            names = ["Косово поље", "Amselfeld", "Field of the black bird", "Champ de merle"]
        elif number == "24":
            names = ["Косовско вино", "Amselfelder"]
        elif number == "26":
            names = ["Метохија", "Metohy"]
        elif number == "27":
            names = ["Кладовски кавијар", "Caviar of Kladovo"]
        elif number == "44":
            names = ["Петровска клобаса", "Петровачка кобасица"]
        rows.append(
            rec(
                id=f"RS-{number}",
                names=names,
                category=category,
                source="zis-rs",
                continent="europe",
                countries=["rs"],
                gi_type="GI",
                product_class=name,
                geographical_area=name,
                extract_status="partial",
                text_language="sr",
                text_source=(
                    "Завод за интелектуалну својину Републике Србије, елаборати ознака регистрованих на име домаћих лица. "
                    "Минералне воде, ћилим, дамаст, пешкири и грнчарија нису узети. "
                    "Ознаке на име страних лица нису узете. Елаборат није рашчлањен."
                ),
                source_url="https://www.zis.gov.rs/prava/oznake-geografskog-porekla/statistika-elaborati-ogp/",
            )
        )
    return rows


def north_macedonia() -> list[dict]:
    page = (ROOT / "_mk_gi.html").read_text(encoding="utf-8", errors="replace")
    cards = re.findall(r"<div class='card'>(.*?)</div></div></div>", page)
    rows = []
    seen = set()
    for card in cards:
        fields = {
            label.strip(): value.strip()
            for label, value in re.findall(
                r"<small class='text-muted'>([^<]+)</small><h[36] class='my-0'>([^<]*)",
                card,
            )
        }
        name = fields.get("Title", "").strip()
        kind = fields.get("Type", "")
        if not name or re.search(r"вода", kind, re.I):
            continue
        low = f"{name} {kind}".lower()
        if "вино" in low:
            category = "wine"
        elif "сире" in low:
            category = "cheese"
        elif "чај" in low:
            category = "tea"
        elif re.search(r"мед", low):
            category = "honey"
        elif "грав" in low:
            category = "pulse"
        elif "ајвар" in low or "пипер" in low:
            category = "vegetable"
        elif "костен" in low:
            category = "nut"
        elif "боровин" in low:
            category = "fruit"
        elif "печур" in low or "вргањ" in low:
            category = "other_food"
        else:
            category = classify(low)
        number = fields.get("Registration number") or fields.get("Application number") or name
        ident = re.sub(r"[^\w]+", "-", number, flags=re.U).strip("-")
        if ident in seen:
            ident = f"{ident}-{len(rows) + 1}"
        seen.add(ident)
        protected = fields.get("Protected with", "")
        rows.append(
            rec(
                id=f"MK-{ident}",
                names=[name],
                category=category,
                source="ippo-mk",
                continent="europe",
                countries=["mk"],
                gi_type="GI" if "географска ознака" in protected else "AO",
                product_class=kind,
                registration_date=fields.get("Registration date", ""),
                geographical_area=fields.get("Region", ""),
                extract_status="partial",
                text_language="mk",
                text_source=(
                    "Државен завод за индустриска сопственост, пребарување на географски ознаки. "
                    "Минералните и изворските води не се земени. Елаборатот не е рашчленет."
                ),
                source_url="http://ippo.gov.mk/Search/GI.aspx",
            )
        )
    return rows


def bosnia() -> list[dict]:
    page = (ROOT / "_ba_gi.html").read_text(encoding="utf-8", errors="replace")
    start = page.find('id="tablepress-111"')
    end = page.find("</table>", start)
    rows = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page[start:end], re.S):
        cells = [
            re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", cell))).strip()
            for cell in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        ]
        if len(cells) < 8 or cells[2] != "Hrana" or cells[1] == "GTS" or cells[6] != "Registrovan":
            continue
        raw = cells[4].replace("„", "").replace("“", "").replace("”", "").replace('"', "")
        names = [part.strip() for part in raw.split("/") if part.strip()]
        name_low = raw.lower()
        class_low = cells[5].lower()
        if "sirev" in class_low:
            category = "cheese"
        elif "kajmak" in name_low:
            category = "dairy"
        elif "mesni" in class_low:
            category = "meat" if "ćevap" in name_low else "charcuterie"
        elif "ulj" in name_low or "ulja" in class_low:
            category = "olive_oil" if "maslin" in name_low else "oil"
        elif re.search(r"(?<![a-zčćžšđ])med(?![a-zčćžšđ])", name_low):
            category = "honey"
        elif "pekmez" in name_low or "ćupter" in name_low:
            category = "fruit"
        elif "kukuruz" in name_low:
            category = "other_food"
        else:
            category = "vegetable"
        rows.append(
            rec(
                id=f"BA-{cells[0]}",
                names=names,
                category=category,
                source="fsa-ba",
                continent="europe",
                countries=["ba"],
                gi_type="AO" if cells[1] == "ZOP" else "GI",
                product_class=cells[5],
                registration_date=cells[7],
                geographical_area=names[0],
                extract_status="partial",
                text_language="bs",
                text_source=(
                    "Agencija za sigurnost hrane Bosne i Hercegovine, registar zaštićenih oznaka. "
                    "Garantirano tradicionalni specijaliteti nisu uzeti. "
                    "Izvod iz registra nema granicu područja ni specifikaciju."
                ),
                source_url="https://fsa.gov.ba/bs/politika-kvaliteta/oblast/geografsko-porijeklo/",
            )
        )
    return rows


def philippines() -> list[dict]:
    items = [
        ("GUIMARAS-MANGOES", "Guimaras Mangoes", "fruit", "mango"),
        ("ASIN-TIBUOK", "Alburquerque Asin Tibuok", "salt", "salt"),
    ]
    rows = []
    for code, name, category, product in items:
        rows.append(
            rec(
                id=f"PH-{code}",
                names=[name],
                category=category,
                source="pia-ph",
                continent="asia",
                countries=["ph"],
                gi_type="GI",
                product_class=product,
                geographical_area=name,
                extract_status="no_document",
                text_language="en",
                text_source=(
                    "Philippine Information Agency: four geographical indications are registered. "
                    "Aklan Piña and T'nalak Tau Sebu are textiles and are not included. "
                    "The specification is not in that notice."
                ),
                source_url="https://pia.gov.ph/news/asean-geographical-indications-protect-local-identity-livelihoods/",
            )
        )
    return rows


def main() -> None:
    rows = []
    rows.extend(united_states())
    rows.extend(canada())
    rows.extend(turkey_rows())
    rows.extend(thailand())
    rows.extend(indonesia())
    rows.extend(switzerland())
    rows.extend(mexico())
    rows.extend(peru())
    rows.extend(cambodia())
    rows.extend(new_zealand())
    rows.extend(vietnam())
    rows.extend(rooibos())
    rows.extend(ceylon_tea())
    rows.extend(korea())
    rows.extend(korea_seafood())
    rows.extend(georgia())
    rows.extend(moldova())
    rows.extend(united_kingdom())
    rows.extend(russia())
    rows.extend(ukraine())
    rows.extend(bolivia())
    rows.extend(armenia())
    rows.extend(morocco())
    rows.extend(ecuador())
    rows.extend(uruguay())
    rows.extend(malaysia())
    rows.extend(philippines())
    rows.extend(norway())
    rows.extend(serbia())
    rows.extend(bangladesh())
    rows.extend(central_america())
    rows.extend(pakistan())
    rows.extend(north_macedonia())
    rows.extend(bosnia())
    seen = set()
    kept = []
    for row in rows:
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        kept.append(row)
    with OUT.open("w", encoding="utf-8") as fh:
        for row in kept:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("wrote", len(kept))
    print(Counter(row["source"] for row in kept))
    print(Counter(row["continent"] for row in kept))
    print(Counter(row["extract_status"] for row in kept))


if __name__ == "__main__":
    main()
