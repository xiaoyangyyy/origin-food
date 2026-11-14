# -*- coding: utf-8 -*-
"""Crawl official geographical-indication records for cheese, wine, spirits, ham and tea.

Source: the European Commission's eAmbrosia register (public API) and, where the
product specification is not attached, the Official Journal text via the EU
Publications Office CELLAR. Commission documents are reused under CC BY 4.0
(Decision 2011/833/EU).
"""

from __future__ import annotations

import argparse
import html
import io
import json
import re
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

import pymupdf
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent
REGISTER_PATH = ROOT / "_register.json"
OUT_PATH = ROOT / "gi.jsonl"
SUMMARY_PATH = ROOT / "summary.json"
LOG_PATH = ROOT / "crawl.log"

API = "https://webgate.ec.europa.eu/eambrosia-api/api/geographical-indications"
CELLAR = "https://publications.europa.eu/resource/celex/"
UA = "gi-dataset/1.0 (public-register research; contact local)"

KEEP_STATUS = {"REGISTERED", "PUBLISHED"}

HAM_RE = re.compile(
    r"(?i)("
    r"\bhams?\b|jambons?|prosciutt[oi]|schinken|jam[oó]n|presuntos?|"
    r"szynk[aię]|pr[sš]ut|šunk[ae]|\bsunka\b|\bsonka\b|skink[ao]|kinkku|"
    r"火腿|lac[oó]n|\bspeck\b|prisuttu|zašink|\bcrudo\b"
    r")"
)

AREA_RE = [
    r"geographical areas?",
    r"(?:concise )?def[ei]nition of the geographical area",
    r"demarcated geographical area",
    r"demarcated area",
    r"defined geographical area",
    r"aire g[eé]ographique(?: de production| d[eé]limit[eé]e)?",
    r"aire parcellaire d[eé]limit[eé]e",
    r"aire de proximit[eé] imm[eé]diate",
    r"zone d[eé]limit[eé]e",
    r"zone g[eé]ographique",
    r"d[eé]limitation de l.aire",
    r"informations d[eé]taill[eé]es sur la zone g[eé]ographique",
    r"zona geografica(?: delimitata| di produzione)?",
    r"zona di produzione(?: delle uve)?",
    r"zona tipica di produzione",
    r"delimitazione della zona(?: geografica| di produzione| di trasformazione)?",
    r"zona delimitata",
    r"[aá]rea geogr[aá]fica(?: delimitada| de produ[cç][aã]o)?",
    r"delimitaci[oó]n de la zona(?: geogr[aá]fica)?",
    r"zona de (?:producci[oó]n|elaboraci[oó]n)",
    r"geografisches gebiet",
    r"abgegrenztes (?:geografisches )?gebiet",
    r"gebiet der erzeugung",
    r"geografisch gebied",
    r"afgebakend gebied",
    r"obszar geograficzny",
    r"geografsko (?:obmo[cč]je|podro[cč]je)",
    r"zemljopisno podru[cč]je",
    r"geografick[eé] [uú]zem[ií]",
    r"detailed information on the geographical area",
]
METHOD_RE = [
    r"methods? of production",
    r"production methods?",
    r"methods? of obtaining(?: the product)?",
    r"description of the method of production",
    r"m[eé]thodes? d.obtention",
    r"m[eé]thodes? de production",
    r"metodo di ottenimento(?: del prodotto| del prosciutto)?",
    r"metodo di produzione",
    r"m[eé]todo de obtenci[oó]n",
    r"m[eé]todo de produ[cç][aã]o",
    r"herstellungsverfahren",
    r"erzeugungsverfahren",
    r"wijze van verkrijgen",
    r"metoda produkcji",
    r"prati[cq]ues vitivinicoles",
    r"prati[cq]ues [œoe]nologiques(?: et traitements physiques)?",
    r"wine-?making practices",
    r"oenological practices",
    r"specific oenological practices",
    r"pratiche enologiche",
    r"norme per la (?:vinificazione|viticoltura)",
    r"pr[aá]cticas enol[oó]gicas",
    r"pr[aá]cticas (?:vitivin[ií]colas|culturales)",
    r"weinbereitungsverfahren",
    r"[oö]nologische verfahren",
    r"specific steps in production(?: that must take place in the (?:defined|identified) geographical area)?",
    r"feed \(for products of animal origin only\)",
    r"raw materials(?: \(for processed products only\))?",
    r"mati[eè]res premi[eè]res",
    r"alimentation(?: des animaux)?",
    r"rendements?(?: maximaux| butoir)?",
    r"maximum yields?",
    r"rese massime",
    r"modes de conduite",
    r"vinification",
    r"transformation, [eé]laboration(?:, [eé]levage, conditionnement, stockage)?",
]
STOP_RE = [
    r"lien avec(?: la zone g[eé]ographique)?",
    r"link with the geographical area",
    r"link of product",
    r"legame con la zona geografica",
    r"v[ií]nculo con la zona geogr[aá]fica",
    r"proof of origin",
    r"preuve de l.origine",
    r"inspection bod(?:y|ies)",
    r"organisme de contr[oô]le",
    r"labell?ing",
    r"[eé]tiquetage",
    r"etichettatura",
    r"etiquetado",
    r"raisins de cuve",
    r"wine grape varieties",
    r"enc[eé]pagement",
    r"c[eé]pages",
    r"pi[eè]ces justificatives",
    r"conditions suppl[eé]mentaires",
    r"national requirements",
    r"exigences nationales",
    r"contr[oô]les?",
    r"description du ou des vins",
    r"cat[eé]gories de produits",
    r"mentions traditionnelles",
    r"name(?: of the product)?",
    r"description of (?:the )?(?:agricultural )?product",
    r"type of product",
]

HEAD_PREFIX = re.compile(
    r"^(?:(?:\d+|[IVX]{1,6})\s*[\.\)°\-–]\s*|(?:[a-z])[\.\)]\s*)+",
    re.I,
)
CELEX_RE = re.compile(r"CELEX(?::|%3A|%3a)([0-9A-Za-z]+)(?:%28|\()(\d+)(?:%29|\))?", re.I)
OJ_RE = re.compile(r"OJ:([A-Z]_\d+)", re.I)
WS_RE = re.compile(r"[ \t]+")
LETTER_RE = re.compile(r"[^\W\d_]", re.UNICODE)

_log_lock = threading.Lock()
_out_lock = threading.Lock()


def log(msg: str) -> None:
    line = f"{datetime.now().strftime('%H:%M:%S')} {msg}"
    with _log_lock:
        print(line, flush=True)
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def fetch(url: str, accept: str, timeout: int = 90, retries: int = 6) -> bytes:
    headers = {"User-Agent": UA, "Accept": accept}
    if "publications.europa.eu" in url:
        headers["Accept-Language"] = "eng"
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (404, 400, 410):
                raise
            time.sleep(min(40, 2 ** attempt))
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(min(40, 2 ** attempt))
    raise RuntimeError(f"fetch failed {url}: {last}")


def fetch_json(url: str) -> dict:
    return json.loads(fetch(url, "application/json", timeout=180).decode("utf-8"))


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def collect_register() -> list[dict]:
    """Union several list passes. The register pages are not stably sorted."""
    found: dict[str, dict] = {}
    if REGISTER_PATH.exists():
        try:
            for row in json.loads(REGISTER_PATH.read_text(encoding="utf-8")):
                found[row["giIdentifier"]] = row
            log(f"register seed {len(found)}")
        except (OSError, json.JSONDecodeError):
            found = {}
    reported = 0
    for attempt in range(5):
        before = len(found)
        for page in range(12):
            data = fetch_json(f"{API}?page={page}&size=500")
            reported = int(data.get("totalElements") or reported)
            for row in data.get("content") or []:
                found[row["giIdentifier"]] = row
            if data.get("last"):
                break
        log(f"register pass {attempt + 1} unique={len(found)} reported={reported}")
        if reported and len(found) >= reported:
            break
        if len(found) == before:
            break
    rows = list(found.values())
    REGISTER_PATH.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    log(f"register saved {len(rows)} reported={reported}")
    return rows


def load_register(refresh: bool) -> list[dict]:
    if REGISTER_PATH.exists() and not refresh:
        rows = json.loads(REGISTER_PATH.read_text(encoding="utf-8"))
        uniq = {r["giIdentifier"]: r for r in rows}
        if len(uniq) >= 3600:
            log(f"register cache {len(uniq)}")
            return list(uniq.values())
        log(f"register cache only {len(uniq)}, refreshing")
    return collect_register()


def cn_codes(row: dict) -> list[str]:
    out = []
    for item in row.get("cnClassification") or []:
        text = (item.get("cnText") or "").strip()
        if text:
            out.append(text)
    return out


def names_of(row: dict) -> list[str]:
    return [n.strip() for n in (row.get("protectedNames") or []) if n and n.strip()]


GROUPS = {
    "cheese": "奶酪",
    "wine": "酒",
    "spirit": "酒",
    "ham": "火腿",
    "tea": "茶",
    "coffee": "咖啡",
    "olive_oil": "橄榄油",
    "fruit": "水果",
    "vegetable": "蔬菜",
    "pulse": "豆类",
    "bakery": "面包点心",
    "pasta": "面食",
    "honey": "蜂蜜",
    "dairy": "乳制品",
    "beer": "啤酒",
    "cider": "苹果酒",
    "salt": "食盐",
    "fish": "鱼和海鲜",
    "nut": "坚果",
    "meat": "肉类",
    "charcuterie": "肉制品",
    "rice": "米",
    "vinegar": "醋",
    "oil": "油脂",
    "spice": "香料",
    "other_food": "其他食物",
}


def _cn_hit(codes: list[str], prefix: str) -> bool:
    return any(code.replace(" ", "").startswith(prefix) for code in codes)


def classify(row: dict) -> str | None:
    reg = row.get("registration") or {}
    if row.get("removedFlag"):
        return None
    if reg.get("status") not in KEEP_STATUS:
        return None
    kind = row.get("productType")
    if kind == "Wine":
        return "wine"
    if kind == "Spirit drink":
        return "spirit"
    if kind != "Food":
        return None
    codes = cn_codes(row)
    blob = " | ".join(names_of(row))
    if HAM_RE.search(blob):
        return "ham"
    if _cn_hit(codes, "0902"):
        return "tea"
    if _cn_hit(codes, "0901"):
        return "coffee"
    if _cn_hit(codes, "0406"):
        return "cheese"
    if _cn_hit(codes, "0409"):
        return "honey"
    if _cn_hit(codes, "2209"):
        return "vinegar"
    if _cn_hit(codes, "2203"):
        return "beer"
    if _cn_hit(codes, "2206"):
        return "cider"
    if _cn_hit(codes, "1509"):
        return "olive_oil"
    if _cn_hit(codes, "2501"):
        return "salt"
    if _cn_hit(codes, "1006"):
        return "rice"
    if _cn_hit(codes, "03"):
        return "fish"
    if _cn_hit(codes, "1905"):
        return "bakery"
    if _cn_hit(codes, "1902"):
        return "pasta"
    if _cn_hit(codes, "0713"):
        return "pulse"
    if _cn_hit(codes, "0802"):
        return "nut"
    if _cn_hit(codes, "08"):
        return "fruit"
    if _cn_hit(codes, "07"):
        return "vegetable"
    if _cn_hit(codes, "02"):
        return "meat"
    if _cn_hit(codes, "16"):
        return "charcuterie"
    if _cn_hit(codes, "04"):
        return "dairy"
    if _cn_hit(codes, "15"):
        return "oil"
    if _cn_hit(codes, "09"):
        return "spice"
    return "other_food"


def parse_day(value: str | None) -> str:
    if not value:
        return ""
    value = value.strip()
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    return value


def score_doc(name: str, temporary: bool) -> int:
    n = (name or "").lower()
    score = 0
    if any(h in n for h in ("spe_", "specification", "disciplinare", "pliego", "pflicht", "cahier", "cdc")):
        score += 50
    if "technical file" in n:
        score += 35
    if n.endswith(".pdf"):
        score += 8
    if n.endswith(".docx") or n.endswith(".doc"):
        score += 4
    if any(h in n for h in ("temp", "tempor", "modif temp", "modificat_temporaire")):
        score -= 60
    if temporary:
        score -= 40
    if "communication" in n:
        score -= 8
    return score


def pick_document(row: dict) -> dict | None:
    best = None
    reg = row.get("registration") or {}
    candidates = []
    for doc in reg.get("document") or []:
        candidates.append((doc, False, parse_day(reg.get("registrationDate"))))
    for amend in row.get("amendment") or []:
        if amend.get("status") != "APPROVED":
            continue
        temporary = "TEMP" in (amend.get("type") or "")
        for doc in amend.get("document") or []:
            candidates.append((doc, temporary, parse_day(amend.get("approvalDate"))))
    for doc, temporary, day in candidates:
        if not doc.get("uri"):
            continue
        scored = (score_doc(doc.get("text") or "", temporary), day or "")
        if best is None or scored > best[0]:
            best = (scored, doc, temporary)
    if not best:
        return None
    doc = best[1]
    return {
        "name": doc.get("text") or "",
        "uri": doc.get("uri"),
        "temporary": best[2],
    }


def publications(row: dict) -> list[dict]:
    found = []
    reg = row.get("registration") or {}
    for pub in reg.get("officialPublication") or []:
        found.append(pub)
    for amend in row.get("amendment") or []:
        for pub in amend.get("officialPublication") or []:
            found.append(pub)
    return found


def celex_of(uri: str) -> str | None:
    if not uri:
        return None
    match = CELEX_RE.search(uri)
    if not match:
        return None
    base, num = match.group(1), match.group(2)
    if num:
        return f"{base}({num})"
    return base


def letters(text: str) -> int:
    return len(LETTER_RE.findall(text or ""))


def clean_lines(text: str) -> list[str]:
    lines = []
    for raw in text.replace("\xa0", " ").replace("\r", "\n").splitlines():
        line = WS_RE.sub(" ", raw).strip()
        if not line or line in {"—", "-", "–", "☒", "☐", "|"}:
            continue
        if re.fullmatch(r"\d{1,3}\s*/\s*\d{1,3}", line):
            continue
        if re.fullmatch(r"\d{1,3}", line):
            continue
        lines.append(line)
    return lines


def heading_kind(line: str) -> str | None:
    if len(line) > 180:
        return None
    body = HEAD_PREFIX.sub("", line).strip(" :-–—.")
    if len(body) < 4 or len(body) > 150:
        return None
    low = body.lower()
    for kind, patterns in (("stop", STOP_RE), ("area", AREA_RE), ("method", METHOD_RE)):
        for pattern in patterns:
            match = re.match(pattern, low, flags=re.I)
            if not match:
                continue
            rest = low[match.end():].strip(" :-–—.")
            if rest == "" or len(rest) <= 45 or (len(pattern) >= 18 and len(low) <= 150):
                return kind
    return None


def rehome(area_parts: list[str], method_parts: list[str]) -> tuple[list[str], list[str]]:
    """Some wine forms print the section number before the previous section's body."""
    kept_area = []
    for part in area_parts:
        low = part.lower()
        cut = -1
        for phrase in (
            "la zone géographique",
            "the geographical area",
            "l'aire géographique",
            "il territorio",
            "la zona geografica",
        ):
            idx = low.find(phrase)
            if idx > 180 and ("pratique" in low[:idx] or "type de pratique" in low[:idx]):
                cut = idx
                break
        if cut > 0:
            moved = part[:cut].strip()
            stay = part[cut:].strip()
            if letters(moved) >= 40:
                method_parts.append(moved)
            if letters(stay) >= 40:
                kept_area.append(stay)
        elif "type de pratique" in low[:600] and "zone géographique" not in low:
            method_parts.append(part)
        else:
            kept_area.append(part)
    return kept_area, method_parts


def slice_sections(text: str) -> tuple[str, str]:
    area_parts: list[str] = []
    method_parts: list[str] = []
    current = None
    buf: list[str] = []

    def flush() -> None:
        nonlocal buf, current
        chunk = "\n".join(buf).strip()
        if current == "area" and letters(chunk) >= 40:
            area_parts.append(chunk)
        elif current == "method" and letters(chunk) >= 40:
            method_parts.append(chunk)
        buf = []

    for line in clean_lines(text):
        kind = heading_kind(line)
        if kind:
            flush()
            current = kind if kind in {"area", "method"} else None
            tail = re.split(r"\s*[:：]\s*", HEAD_PREFIX.sub("", line), maxsplit=1)
            if current and len(tail) == 2 and letters(tail[1]) >= 12:
                buf.append(tail[1].strip())
            continue
        if current:
            buf.append(line)
    flush()
    area_parts, method_parts = rehome(area_parts, method_parts)
    area = "\n\n".join(area_parts).strip()
    method = "\n\n".join(method_parts).strip()
    return area[:20000], method[:25000]


def bytes_to_text(data: bytes, name: str) -> str:
    if data[:5] == b"%PDF-":
        doc = pymupdf.open(stream=data, filetype="pdf")
        try:
            return "\n".join(page.get_text() for page in doc)
        finally:
            doc.close()
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            xml = zf.read("word/document.xml")
        root = ET.fromstring(xml)
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paras = []
        for para in root.iter(ns + "p"):
            paras.append("".join(node.text or "" for node in para.iter(ns + "t")))
        return "\n".join(paras)
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        decoded = data.decode("utf-16le", errors="ignore")
        parts = re.findall(r"[A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9 ,.;:'’\"()/%°+\-\n]{50,}", decoded)
        return "\n".join(parts)
    if data[:5].lstrip().startswith(b"{\\rtf"):
        raw = data.decode("latin-1", errors="ignore")
        raw = re.sub(r"\\par[d]?", "\n", raw)
        raw = re.sub(r"\\'[0-9a-fA-F]{2}", " ", raw)
        raw = re.sub(r"\\[a-zA-Z]+\d* ?", " ", raw)
        return raw
    sample = data[:200].lstrip().lower()
    if sample.startswith(b"<") or sample.startswith(b"<?xml") or b"<html" in sample:
        return html_to_text(data.decode("utf-8", errors="replace"))
    return ""


def html_to_text(source: str) -> str:
    source = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", source)
    source = re.sub(r"(?i)<br\s*/?>", "\n", source)
    source = re.sub(r"(?i)</(p|div|h1|h2|h3|h4|tr|li|title)>", "\n", source)
    source = re.sub(r"(?s)<[^>]+>", " ", source)
    return html.unescape(source)


def guess_language(name: str, source: str) -> str:
    match = re.search(r"SPE_([A-Z]{2})", name or "", flags=re.I)
    if match:
        return match.group(1).lower()
    if source == "official_journal":
        return "en"
    return ""


def publication_resources(row: dict) -> list[tuple[int, str, str, str]]:
    found = []
    for pub in publications(row):
        uri = pub.get("uri") or ""
        day = parse_day(pub.get("date"))
        cx = celex_of(uri)
        if cx:
            rank = 0 if "XC" in cx or re.search(r"X", cx[4:8] or "") else 1
            url = CELLAR + cx.replace("(", "%28").replace(")", "%29")
            found.append((rank, day, url, cx))
            continue
        match = OJ_RE.search(uri)
        if match:
            key = match.group(1)
            found.append((0, day, "https://publications.europa.eu/resource/oj/" + key, key))
    found.sort()
    return found


def cellar_text(row: dict) -> tuple[str, str]:
    best_text = ""
    best_key = ""
    best_score = -1
    seen = set()
    for _rank, _day, url, key in publication_resources(row)[:6]:
        if key in seen:
            continue
        seen.add(key)
        try:
            data = fetch(url, "application/xhtml+xml", timeout=70, retries=2)
        except Exception as exc:  # noqa: BLE001
            log(f"cellar miss {key} {exc}")
            continue
        if not data or data[:1] not in (b"<", b"\xef"):
            continue
        text = html_to_text(data.decode("utf-8", errors="replace"))
        area, method = slice_sections(text)
        score = letters(area) + letters(method)
        if score > best_score:
            best_text, best_key, best_score = text, key, score
        if letters(area) >= 80 and letters(method) >= 80:
            break
    return best_text, best_key


def record_from(row: dict, category: str) -> dict:
    reg = row.get("registration") or {}
    legal = row.get("legalInstrument") or {}
    return {
        "id": row.get("giIdentifier"),
        "file_number": reg.get("fileNumber"),
        "names": names_of(row),
        "category": category,
        "group": GROUPS.get(category, category),
        "source": "eambrosia",
        "gi_type": row.get("giType"),
        "product_type": row.get("productType"),
        "countries": row.get("countries") or [],
        "third_country": bool(row.get("thirdCountry")),
        "status": reg.get("status"),
        "registration_date": parse_day(reg.get("registrationDate")),
        "publication_date": parse_day(reg.get("publicationDate")),
        "cn_codes": cn_codes(row),
        "legal_instrument": {"text": legal.get("text"), "uri": legal.get("uri")},
        "publications": [
            {"text": p.get("text"), "uri": p.get("uri"), "date": parse_day(p.get("date"))}
            for p in publications(row)
            if p.get("uri")
        ],
        "spec_document": None,
        "text_source": None,
        "text_language": "",
        "geographical_area": "",
        "method": "",
        "spec_excerpt": "",
        "extract_status": "no_document",
        "register_api": f"{API}/{row.get('giIdentifier')}",
    }


def fill_status(rec: dict, full_text: str) -> None:
    area_ok = letters(rec["geographical_area"]) >= 80
    method_ok = letters(rec["method"]) >= 80
    if area_ok and method_ok:
        rec["extract_status"] = "ok"
        rec["spec_excerpt"] = ""
    elif area_ok or method_ok:
        rec["extract_status"] = "partial"
        rec["spec_excerpt"] = ""
    elif letters(full_text) >= 200:
        rec["extract_status"] = "unparsed"
        rec["spec_excerpt"] = "\n".join(clean_lines(full_text))[:8000]
    elif rec.get("spec_document") or rec.get("text_source"):
        rec["extract_status"] = "no_text"
    else:
        rec["extract_status"] = "no_document"


def process(row: dict, category: str) -> dict:
    rec = record_from(row, category)
    spec = pick_document(row)
    full_text = ""
    if spec:
        rec["spec_document"] = {"name": spec["name"], "uri": spec["uri"], "temporary": spec["temporary"]}
        try:
            data = fetch(spec["uri"], "application/pdf,application/octet-stream,*/*", timeout=120)
            full_text = bytes_to_text(data, spec["name"])
            area, method = slice_sections(full_text)
            rec["geographical_area"] = area
            rec["method"] = method
            rec["text_source"] = "product_specification"
            rec["text_language"] = guess_language(spec["name"], "product_specification")
        except Exception as exc:  # noqa: BLE001
            log(f"spec fail {rec['id']} {exc}")
    if letters(rec["geographical_area"]) < 80 or letters(rec["method"]) < 80:
        oj, cx = cellar_text(row)
        if oj:
            area, method = slice_sections(oj)
            if letters(area) > letters(rec["geographical_area"]):
                rec["geographical_area"] = area
                rec["text_source"] = rec["text_source"] or "official_journal"
            if letters(method) > letters(rec["method"]):
                rec["method"] = method
                if not rec["text_source"]:
                    rec["text_source"] = "official_journal"
            if letters(area) >= 80 or letters(method) >= 80:
                if rec["text_source"] == "product_specification" and (
                    letters(rec["geographical_area"]) >= 80 and letters(rec["method"]) >= 80
                ):
                    pass
                elif not full_text:
                    rec["text_source"] = "official_journal"
                    rec["text_language"] = rec["text_language"] or "en"
                    full_text = oj
            if not full_text:
                full_text = oj
            rec["journal_celex"] = cx
    fill_status(rec, full_text)
    return rec


def done_ids(retry_weak: bool, new_only: bool = False) -> set[str]:
    if not OUT_PATH.exists():
        return set()
    keep = set()
    strong = {"ok"} if retry_weak else {"ok", "partial"}
    with OUT_PATH.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if new_only or row.get("extract_status") in strong:
                keep.add(row["id"])
    return keep


def append_rec(rec: dict) -> None:
    with _out_lock:
        with OUT_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def summarize(rows: list[dict]) -> None:
    by_cat: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for row in rows:
        by_cat[row["category"]] = by_cat.get(row["category"], 0) + 1
        by_status[row["extract_status"]] = by_status.get(row["extract_status"], 0) + 1
    rows.sort(key=lambda row: (row.get("category") or "", row.get("id") or ""))
    with OUT_PATH.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    summary = {
        "source": "eAmbrosia geographical indications register, European Commission",
        "api": API,
        "records": len(rows),
        "by_category": by_cat,
        "by_extract_status": by_status,
        "written": datetime.now(timezone.utc).isoformat(),
    }
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"summary {summary}")


def load_output() -> list[dict]:
    if not OUT_PATH.exists():
        return []
    rows = []
    with OUT_PATH.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    latest = {}
    for row in rows:
        latest[row["id"]] = row
    return list(latest.values())


def self_test() -> None:
    samples = {
        "longjing": ROOT / "_samples" / "longjing.pdf",
        "parma": ROOT / "_samples" / "parma.pdf",
        "tolosan": ROOT / "_samples" / "tolosan.bin",
        "chateauneuf": ROOT / "_samples" / "chateauneuf.pdf",
        "comte": ROOT / "_samples" / "comte.pdf",
        "darjeeling": ROOT / "_probe_pdf.pdf",
    }
    for name, path in samples.items():
        if not path.exists():
            print(name, "missing")
            continue
        text = bytes_to_text(path.read_bytes(), path.name)
        area, method = slice_sections(text)
        print(f"== {name} letters text={letters(text)} area={letters(area)} method={letters(method)}")
        print("AREA:", area[:180].replace("\n", " | "))
        print("METHOD:", method[:180].replace("\n", " | "))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh-register", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--retry-weak", action="store_true")
    parser.add_argument("--new-only", action="store_true")
    parser.add_argument("--categories", default="all")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    wanted = {c.strip() for c in args.categories.split(",") if c.strip()}
    keep_all = "all" in wanted
    rows = load_register(args.refresh_register)
    selected = []
    for row in rows:
        category = classify(row)
        if category and (keep_all or category in wanted):
            selected.append((row, category))
    selected.sort(key=lambda item: item[0].get("giIdentifier") or "")
    if args.limit:
        selected = selected[: args.limit]
    skip = done_ids(args.retry_weak, args.new_only)
    todo = [(row, cat) for row, cat in selected if row.get("giIdentifier") not in skip]
    log(f"selected {len(selected)} skip {len(skip)} todo {len(todo)} categories {sorted(wanted)}")
    done = 0

    def work(item):
        row, category = item
        return process(row, category)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(work, item) for item in todo]
        for fut in as_completed(futures):
            rec = fut.result()
            append_rec(rec)
            done += 1
            if done % 20 == 0 or done == len(todo):
                log(f"{done}/{len(todo)} {rec['id']} {rec['category']} {rec['extract_status']}")
    summarize(load_output())


if __name__ == "__main__":
    main()
