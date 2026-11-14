# -*- coding: utf-8 -*-
"""Official origin-food registers for Africa, South America and Oceania.

Brazil: INPI bibliographic PDFs, delimited area in Portuguese.
Australia: Wine Australia Register of Protected GIs.
Argentina: INV list of wine GIs and DOCs.
Chile: SUBREI list of geographical indications and denominations.
South Africa: Wine of Origin production areas (SAWIS).
OAPI: protected food GIs in French-speaking Africa, English register text.
Colombia: SIC agro-food denominations of origin.
"""

import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "regions.jsonl"

NONFOOD = re.compile(
    r"couro|cer[aâ]mica|m[aá]rmore|bordado|renda|cal[cç]ado|artesanato|"
    r"pedra|joia|j[oó]ia|m[oó]vel|tecido|opala|granito|madeira|capim dourado|"
    r"alfarer|chamanto|manta|loza|joyer|sombrero|cester|crin|poncho|"
    r"loincloth|hat\b|pagne|algod[aã]o",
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
    return base


def food_name(product: str) -> bool:
    return not NONFOOD.search(product or "")


def brazil() -> list[dict]:
    rows = []
    for path, kind in ((ROOT / "_br_ip.pdf", "IP"), (ROOT / "_br_do.pdf", "DO")):
        if not path.exists():
            continue
        text = "\n".join(page.get_text() for page in pymupdf.open(path))
        chunks = re.split(
            r"N[uú]mero\s*\nRequerente\s*\nN[ºo] de fls\.\s*\nNome geogr[aá]fico/Gent[ií]lico\s*\n"
            r"Pa[ií]s/UF\s*\nProduto/Servi[cç]o\s*\nEsp[eé]cie\s*\nData do registro\s*\nDelimita[cç][aã]o\s*\n",
            text,
        )
        for chunk in chunks[1:]:
            lines = [ln.strip() for ln in chunk.splitlines() if ln.strip() and not re.fullmatch(r"\d+", ln)]
            if len(lines) < 8:
                continue
            number = lines[0]
            fls_at = next((i for i, ln in enumerate(lines) if re.search(r"fls\.?$", ln, re.I)), None)
            if fls_at is None or fls_at + 5 >= len(lines):
                continue
            name = lines[fls_at + 1]
            country = lines[fls_at + 2]
            product = lines[fls_at + 3]
            date = ""
            area_start = fls_at + 4
            for i in range(fls_at + 4, min(fls_at + 8, len(lines))):
                if re.fullmatch(r"\d{2}/\d{2}/\d{4}", lines[i]):
                    date = lines[i]
                    area_start = i + 1
                    break
            area = " ".join(lines[area_start:])
            area = re.split(r"\b(?:IG\d|BR4\d)", area)[0].strip()
            if not country.upper().startswith("BR"):
                continue
            if not food_name(product) or not food_name(name):
                continue
            uf = country.split("/")[-1].lower()
            rows.append(
                rec(
                    id=f"BR-{number}",
                    names=[name],
                    category="wine" if re.search(r"vinho|espumante", product, re.I) else "other_food",
                    group="酒" if re.search(r"vinho|espumante", product, re.I) else "其他食物",
                    source="inpi-br",
                    continent="south-america",
                    countries=["br"],
                    product_class=product,
                    gi_type=kind,
                    registration_date=date,
                    geographical_area=area,
                    extract_status="partial" if area else "no_document",
                    text_language="pt",
                    text_source="INPI bibliographic register; delimited area, not the full technical specification",
                    source_url="https://www.gov.br/inpi/pt-br/servicos/indicacoes-geograficas/arquivos/status-pedidos/",
                )
            )
    return rows


def australia() -> list[dict]:
    table = """
Australia
South Eastern Australia
South Australia
Adelaide
Barossa | Barossa Valley
Barossa | Eden Valley | High Eden
Far North | Southern Flinders Ranges
Fleurieu | Currency Creek
Fleurieu | Kangaroo Island
Fleurieu | Langhorne Creek
Fleurieu | McLaren Vale
Fleurieu | Southern Fleurieu
Limestone Coast | Coonawarra
Limestone Coast | Mount Benson
Limestone Coast | Mount Gambier
Limestone Coast | Padthaway
Limestone Coast | Robe
Limestone Coast | Wrattonbully
Lower Murray | Riverland
Mount Lofty Ranges | Adelaide Hills | Lenswood
Mount Lofty Ranges | Adelaide Hills | Piccadilly Valley
Mount Lofty Ranges | Adelaide Plains
Mount Lofty Ranges | Clare Valley
The Peninsulas
New South Wales
Big Rivers | Murray Darling
Big Rivers | Perricoota
Big Rivers | Riverina
Big Rivers | Swan Hill
Central Ranges | Cowra
Central Ranges | Mudgee
Central Ranges | Orange
Hunter Valley | Hunter | Broke Fordwich
Hunter Valley | Hunter | Pokolbin
Hunter Valley | Hunter | Upper Hunter Valley
Northern Rivers | Hastings River
Northern Slopes | New England Australia
South Coast | Shoalhaven Coast
South Coast | Southern Highlands
Southern New South Wales | Canberra District
Southern New South Wales | Gundagai
Southern New South Wales | Hilltops
Southern New South Wales | Tumbarumba
Western Plains
Western Australia
Central Western Australia
Eastern Plains - Inland and North of Western Australia
Greater Perth | Peel
Greater Perth | Perth Hills
Greater Perth | Swan District | Swan Valley
South West Australia | Blackwood Valley
South West Australia | Geographe
South West Australia | Great Southern | Albany
South West Australia | Great Southern | Denmark
South West Australia | Great Southern | Frankland River
South West Australia | Great Southern | Mount Barker
South West Australia | Great Southern | Porongurup
South West Australia | Manjimup
South West Australia | Margaret River
South West Australia | Pemberton
West Australian South East Coastal
Queensland
Queensland | Granite Belt
Queensland | South Burnett
Victoria
Central Victoria | Bendigo
Central Victoria | Goulburn Valley | Nagambie Lakes
Central Victoria | Heathcote
Central Victoria | Strathbogie Ranges
Central Victoria | Upper Goulburn
Gippsland
North East Victoria | Alpine Valleys
North East Victoria | Beechworth
North East Victoria | Glenrowan
North East Victoria | King Valley
North East Victoria | Rutherglen
North West Victoria | Murray Darling
North West Victoria | Swan Hill
Port Phillip | Geelong
Port Phillip | Macedon Ranges
Port Phillip | Mornington Peninsula
Port Phillip | Sunbury
Port Phillip | Yarra Valley
Western Victoria | Grampians | Great Western
Western Victoria | Henty
Western Victoria | Pyrenees
Tasmania
Northern Territory
Australian Capital Territory
""".strip().splitlines()
    states = {
        "Australia",
        "South Eastern Australia",
        "South Australia",
        "New South Wales",
        "Western Australia",
        "Queensland",
        "Victoria",
        "Tasmania",
        "Northern Territory",
        "Australian Capital Territory",
    }
    rows = []
    state = ""
    for line in table:
        parts = [p.strip() for p in line.split("|")]
        if parts[0] in states and len(parts) == 1:
            state = parts[0]
            path = [state]
        elif parts[0] in states:
            state = parts[0]
            path = parts
        else:
            path = [state, *parts]
        name = path[-1]
        rows.append(
            rec(
                id="AU-" + re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-"),
                names=[name],
                category="wine",
                group="酒",
                source="wine-australia",
                continent="oceania",
                countries=["au"],
                product_class="wine",
                geographical_area=" / ".join(p for p in path if p),
                text_language="en",
                text_source="Wine Australia Register of Protected GIs; the legal boundary text is published per GI, this row keeps the official zone, region and subregion",
                source_url="https://www.wineaustralia.com/labelling/register-of-protected-gis-and-other-terms/geographical-indications",
            )
        )
    return rows


def argentina() -> list[dict]:
    path = ROOT / "_ar_ig.pdf"
    if not path.exists():
        return []
    lines = []
    for page in pymupdf.open(path):
        lines.extend(ln.strip() for ln in page.get_text().splitlines() if ln.strip())
    rows = []
    for i, line in enumerate(lines):
        if line not in {"I.G.", "D.O.C."} or i == 0:
            continue
        name = lines[i - 1]
        area_parts = []
        for nxt in lines[i + 1 :]:
            if nxt.startswith("Resolución") or nxt.startswith("RESOL"):
                break
            if nxt in {"I.G.", "D.O.C."}:
                break
            area_parts.append(nxt)
        area = " ".join(area_parts).strip()
        if not area or name in {"Denominación", "Tipo de Indicación"}:
            continue
        rows.append(
            rec(
                id="AR-" + re.sub(r"[^A-Za-z0-9]+", "-", f"{name}-{area}")[:80].strip("-"),
                names=[name],
                category="wine",
                group="酒",
                source="inv-ar",
                continent="south-america",
                countries=["ar"],
                gi_type=line,
                product_class="vino",
                geographical_area=area,
                text_language="es",
                text_source="INV list of recognised wine geographical indications; area is the department and province",
                source_url="https://www.argentina.gob.ar/sites/default/files/i.g._y_d.o.c._de_la_republica_argentina.pdf",
            )
        )
    return rows


SA = [
    ("Breede River Valley", "Robertson", ["Agterkliphoogte", "Bonnievale", "Boesmansrivier", "Eilandia", "Hoopsrivier", "Klaasvoogds", "Le Chasseur", "McGregor", "Vinkrivier"]),
    ("Breede River Valley", "Worcester", ["Aan-de-Doorns", "Goudini", "Nuy", "Scherpenheuvel", "Slanghoek"]),
    ("Breede River Valley", "Swellendam", ["Buffeljags", "Stormsvlei"]),
    ("Klein Karoo", "", ["Montagu", "Tradouw"]),
    ("Klein Karoo", "Calitzdorp", []),
    ("Klein Karoo", "", ["Upper Langkloof", "Outeniqua"]),
    ("Coastal Region", "Cape Point", ["Constantia"]),
    ("Coastal Region", "Darling", ["Groenekloof"]),
    ("Coastal Region", "Paarl", ["Franschhoek Valley", "Wellington", "Simonsberg-Paarl", "Voor Paardeberg"]),
    ("Coastal Region", "Tygerberg", ["Durbanville", "Philadelphia"]),
    ("Coastal Region", "Stellenbosch", ["Jonkershoek Valley", "Papegaaiberg", "Simonsberg-Stellenbosch", "Bottelary", "Devon Valley", "Banghoek"]),
    ("Coastal Region", "Swartland", ["Malmesbury", "Riebeekberg"]),
    ("Coastal Region", "Tulbagh", []),
    ("Olifants River", "Citrusdal Mountain", ["Piekenierskloof"]),
    ("Olifants River", "", ["Bamboes Bay"]),
    ("Olifants River", "Citrusdal Valley", []),
    ("Olifants River", "Lutzville Valley", ["Koekenaap"]),
    ("Olifants River", "", ["Spruitdrift", "Vredendal"]),
    ("", "Overberg", ["Elgin", "Klein River"]),
    ("", "Cape Agulhas", ["Elim"]),
    ("", "Walker Bay", []),
    ("", "Douglas", []),
    ("", "", ["Cederberg", "Ceres", "Hartswater", "Herbertsdale", "Lower Orange", "Prince Albert Valley", "Rietrivier (FS)", "Ruiterbosch", "Swartberg"]),
]


def south_africa() -> list[dict]:
    rows = []
    seen = set()
    units = ["Boberg", "Northern Cape", "Western Cape"]
    for region, district, wards in SA:
        for name, parent in ((district, region), (region, "")):
            if name and name not in seen:
                seen.add(name)
                area = " / ".join(p for p in (region, district) if p) if name == district else region or name
                rows.append(_za(name, area or name))
        for ward in wards:
            if ward not in seen:
                seen.add(ward)
                area = " / ".join(p for p in (region, district, ward) if p)
                rows.append(_za(ward, area))
    for name in units:
        rows.append(_za(name, name))
    return rows


def _za(name: str, area: str) -> dict:
    return rec(
        id="ZA-" + re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-"),
        names=[name],
        category="wine",
        group="酒",
        source="sawis",
        continent="africa",
        countries=["za"],
        product_class="wine",
        geographical_area=area,
        text_language="en",
        text_source="Wine of Origin Scheme production areas; 100% of the grapes must come from the named area. Viticultural practice is not in this list",
        source_url="https://www.sawis.co.za/winelaw/southafrica.php",
    )


OAPI = [
    ("Poivre de Penja", "cm", "spice", "香料", "Littoral and South-West regions of Cameroon: communes of Manjo/Nlohé, Loum, Njombé, Penja, Mbanga and Tombel.", "Berries of the pepper tree. White, black, green and red pepper. Woody, powerful aroma. Recognised 10 September 2013."),
    ("Café Ziama Macenta", "gn", "coffee", "咖啡", "Prefecture of Macenta, southern Guinea: communes of Macenta, Daro, Fassankoni, Kouankan, Nzebela, Ouremai, Sengbèdou, Sérédou and Vasseredou, bordering the Ziama massif.", "Robusta from traditional and clone varieties. All production operations take place in the delimited communes. Recognised 14 March 2014."),
    ("Miel blanc d'Oku", "cm", "honey", "蜂蜜", "Slopes of Mount Oku, Kilum-Ijim forest, North-West Cameroon: communes of Fundong, Belo, Boyo, Kumbo and Elak.", "Multifloral honey, white, naturally creamy, floral and citrus aroma. Recognised 10 September 2013."),
    ("Ananas Pain de sucre du Plateau d'Allada", "bj", "fruit", "水果", "Atlantic department, southern Benin: communes of Abomey-Calavi, Allada, Kpomassè, Toffo, Tori-Bossito and Zè.", "Sugarloaf pineapple, harvested and packed in the delimited communes. Flesh white, sweet, fragile. Recognised 10 September 2013."),
    ("Échalote de Bandiagara", "ml", "vegetable", "蔬菜", "Circles of Bandiagara, Bankass, Koro and Douentza, Mali.", "Allium cepa var. aggregatum. Bulbs whole and firm. All stages of production in the delimited circles. Recognised July 2021."),
    ("Oignon violet de Galmi", "ne", "vegetable", "蔬菜", "Maggia valley, Tahoua region, Niger; Galmi village.", "Violet onion grown under irrigation in the dry season. Flattened bulb, dark purple outer scales, long keeping. Recognised July 2021."),
    ("Kilichi du Niger", "ne", "meat", "肉类", "Far North, North and Adamaoua are cited as the beef source; the protected name is Kilichi du Niger.", "Beef dried and grilled in strips and seasoned with a spicy paste. Cottage production, mainly by butchers. Recognised July 2021."),
    ("Attiéké des Lagunes", "ci", "other_food", "其他食物", "Lagoon departments of Dabou, Grand-Lahou and Jacqueville, Côte d'Ivoire.", "Fermented, steamed cassava semolina, white or yellow. Registered 18 July 2023."),
]


def oapi() -> list[dict]:
    rows = []
    for name, cc, cat, group, area, method in OAPI:
        rows.append(
            rec(
                id="OAPI-" + re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-"),
                names=[name],
                category=cat,
                group=group,
                source="oapi",
                continent="africa",
                countries=[cc],
                geographical_area=area,
                method=method,
                extract_status="ok" if area and method else "partial",
                text_language="en",
                text_source="OAPI protected-GI product page, English text published by OAPI",
                source_url="http://ig-oapi.org/en/indication-geographique-protegee-a-loapi/",
            )
        )
    return rows


COLOMBIA = [
    ("Café de Colombia", "coffee", "咖啡"),
    ("Cholupa del Huila", "fruit", "水果"),
    ("Queso del Caquetá", "cheese", "奶酪"),
    ("Café de Nariño", "coffee", "咖啡"),
    ("Café de Cauca", "coffee", "咖啡"),
    ("Queso Paipa", "cheese", "奶酪"),
    ("Bizcocho de Achira del Huila", "bakery", "面包点心"),
    ("Café de Huila", "coffee", "咖啡"),
    ("Café de Santander", "coffee", "咖啡"),
    ("Café de la Sierra Nevada", "coffee", "咖啡"),
    ("Café de Tolima", "coffee", "咖啡"),
    ("Arroz de la Meseta de Ibagué", "rice", "米"),
    ("Bocadillo Veleño", "other_food", "其他食物"),
    ("Cangrejo Negro de Providencia", "fish", "鱼和海鲜"),
]


def colombia() -> list[dict]:
    rows = []
    for name, cat, group in COLOMBIA:
        rows.append(
            rec(
                id="CO-" + re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-"),
                names=[name],
                category=cat,
                group=group,
                source="sic-co",
                continent="south-america",
                countries=["co"],
                geographical_area="",
                extract_status="no_document",
                text_language="es",
                text_source="SIC list of Colombian agro-food denominations of origin; the resolution with the delimited area is in the public file, not in this list",
                source_url="https://www.sic.gov.co/marcas/denominaciones-de-origen",
            )
        )
    return rows


CHILE_FOOD = [
    ("Sal de Cáhuil - Boyeruca Lo Valdivia", "salt", "食盐"),
    ("Prosciutto de Capitán Pastene", "ham", "火腿"),
    ("Limón de Pica", "fruit", "水果"),
    ("Langosta de Juan Fernández", "fish", "鱼和海鲜"),
    ("Atún de Isla de Pascua", "fish", "鱼和海鲜"),
    ("Cangrejo Dorado de Juan Fernández", "fish", "鱼和海鲜"),
    ("Cordero Chilote", "meat", "肉类"),
    ("Dulces de La Ligua", "bakery", "面包点心"),
    ("Maíz Lluteño", "other_food", "其他食物"),
    ("Sandía de Paine", "fruit", "水果"),
    ("Aceitunas de Azapa", "fruit", "水果"),
    ("Orégano de la Precordillera de Putre", "spice", "香料"),
    ("Tomate Angolino", "vegetable", "蔬菜"),
    ("Dulces de Curacaví", "bakery", "面包点心"),
    ("Aceite de oliva del Valle del Huasco", "olive_oil", "橄榄油"),
    ("Puerro azul de Maquehue", "vegetable", "蔬菜"),
    ("Sidra de Punucapa", "cider", "苹果酒"),
    ("Chicha de Curacaví", "cider", "苹果酒"),
    ("Miel de Alhué", "honey", "蜂蜜"),
    ("Longaniza de Chillán", "charcuterie", "肉制品"),
]


CHILE_WINE = """
Región de Atacama
Región de Coquimbo
Región de Aconcagua
Región del Valle Central
Región del Sur
Región Austral
Valle de Copiapó
Valle de Huasco
Valle del Elqui
Valle del Limarí
Valle del Choapa
Valle del Aconcagua
Valle de Casablanca
Valle de San Antonio
Valle del Maipo
Valle del Rapel
Valle de Curicó
Valle del Maule
Valle del Itata
Valle del Bío-Bío
Valle del Malleco
Valle del Cautín
Valle de Osorno
Valle de Leyda
Valle del Cachapoal
Valle de Colchagua
Valle del Teno
Valle del Lontué
Valle del Claro
Valle del Loncomilla
Valle del Tutuvén
La Serena
Vicuña
Paiguano
Ovalle
Monte Patria
Punitaqui
Río Hurtado
Salamanca
Illapel
Zapallar
Quillota
Hijuelas
Panquehue
Catemu
Llay-Llay
San Felipe
Santa María
Calle Larga
San Esteban
San Juan
Santo Domingo
Cartagena
Lo Abarca
Algarrobo
Valle del Marga-Marga
Santiago
Pirque
Puente Alto
Buin
Isla de Maipo
Talagante
Melipilla
Alhué
María Pinto
Colina
Calera de Tango
Tiltil
Lampa
Rancagua
Requínoa
Rengo
Peumo
Machalí
Coltauco
San Fernando
Los Lingues
Chimbarongo
Nancagua
Santa Cruz
Apalta
Palmilla
Peralillo
Lolol
Marchigüe
Litueche
La Estrella
Paredones
Pumanque
Rauco
Romeral
Vichuquén
Licantén
Molina
Sagrada Familia
Talca
Pencahue
San Clemente
San Rafael
Empedrado
Curepto
San Javier
Villa Alegre
Parral
Linares
Colbún
Longaví
Retiro
Cauquenes
Chillán
Quillón
Portezuelo
Coelemu
Yumbel
Mulchén
Traiguén
Secano Interior
Pajarete
Vino Asoleado
Pisco
""".strip().splitlines()


def chile() -> list[dict]:
    rows = []
    for name, cat, group in CHILE_FOOD:
        rows.append(
            rec(
                id="CL-" + re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-"),
                names=[name],
                category=cat,
                group=group,
                source="subrei-cl",
                continent="south-america",
                countries=["cl"],
                geographical_area=name,
                text_language="es",
                text_source="SUBREI list of Chilean geographical indications; the decree sets the boundary, this row keeps the official term",
                source_url="https://www.subrei.gob.cl/docs/default-source/consultas-ciudadanas/indicaciones-geograficas-de-chile_espanol.pdf",
            )
        )
    for name in CHILE_WINE:
        cat, group = ("spirit", "酒") if name == "Pisco" else ("wine", "酒")
        rows.append(
            rec(
                id="CL-" + re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-"),
                names=[name],
                category=cat,
                group=group,
                source="subrei-cl",
                continent="south-america",
                countries=["cl"],
                product_class="vino" if cat == "wine" else "pisco",
                geographical_area=name,
                text_language="es",
                text_source="SUBREI list of Chilean wine geographical indications and Pisco",
                source_url="https://www.subrei.gob.cl/docs/default-source/consultas-ciudadanas/indicaciones-geograficas-de-chile_espanol.pdf",
            )
        )
    return rows


def argentina_food() -> list[dict]:
    items = [
        ("Aceite de Oliva Virgen Extra de Mendoza", "Mendoza", "olive_oil", "橄榄油"),
        ("Alcauciles Platenses", "La Plata, Buenos Aires", "vegetable", "蔬菜"),
        ("Cereza del Valle de los Antiguos - Patagonia", "Valle de los Antiguos, Santa Cruz", "fruit", "水果"),
        ("Chivito criollo del Norte Neuquino", "Norte Neuquino", "meat", "肉类"),
        ("Salame típico de Colonia Caroya", "Colonia Caroya, Córdoba", "charcuterie", "肉制品"),
    ]
    rows = []
    for name, area, cat, group in items:
        rows.append(
            rec(
                id="AR-FOOD-" + re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-"),
                names=[name],
                category=cat,
                group=group,
                source="magyp-ar",
                continent="south-america",
                countries=["ar"],
                geographical_area=area,
                text_language="es",
                text_source="Secretaría de Agricultura list of recognised food GIs; the resolution text is linked from that page",
                source_url="https://alimentosargentinos.magyp.gob.ar/HomeAlimentos/igdo/productos-reconocidos.php",
            )
        )
    return rows


def main() -> None:
    rows = []
    rows.extend(brazil())
    rows.extend(australia())
    rows.extend(south_africa())
    rows.extend(oapi())
    rows.extend(argentina())
    rows.extend(colombia())
    rows.extend(argentina_food())
    rows.extend(chile())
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
    from collections import Counter
    print("wrote", len(kept))
    print(Counter(r["source"] for r in kept))
    print(Counter(r["continent"] for r in kept))


if __name__ == "__main__":
    main()
