# -*- coding: utf-8 -*-
"""Parse CNIPA geographical-indication protection requirements.

Official notices publish 产地范围 and 质量要求. This script reads a
protection-requirements PDF, or the same text already extracted to a file.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "china.jsonl"

HEAD = re.compile(r"(?m)^(?:##\s*)?(\d+)\.\s*(.+?)地理标志产品保护要求\s*$")
PAGE = re.compile(r"(?m)^-\s*\d+\s*-\s*$")

RULES = [
    ("tea", "茶", ("茶",)),
    ("coffee", "咖啡", ("咖啡",)),
    ("vinegar", "醋", ("醋",)),
    ("spirit", "酒", ("白酒", "烧酒", "威士忌", "白兰地", "朗姆")),
    ("wine", "酒", ("葡萄酒", "红酒", "黄酒", "米酒", "果酒")),
    ("beer", "啤酒", ("啤酒",)),
    ("ham", "火腿", ("火腿",)),
    ("cheese", "奶酪", ("奶酪", "干酪")),
    ("honey", "蜂蜜", ("蜂蜜", "蜂巢蜜")),
    ("salt", "食盐", ("食盐", "井盐", "海盐", "湖盐")),
    ("rice", "米", ("大米", "香米", "稻米", "糯米", "黑米")),
    ("oil", "油脂", ("茶油", "菜籽油", "花生油", "芝麻油", "核桃油", "亚麻籽油", "橄榄油", "籽油", "食用油")),
    ("fish", "鱼和海鲜", ("鱼", "虾", "蟹", "贝", "海参", "鲍", "蚝", "牡蛎", "扇贝", "鱿鱼", "墨鱼", "海带", "紫菜")),
    ("meat", "肉类", ("牛肉", "羊肉", "猪肉", "鸡肉", "鸭", "鹅", "驴肉", "牦牛")),
    ("charcuterie", "肉制品", ("腊肉", "香肠", "腊肠", "培根", "酱肉", "风肉", "板鸭")),
    ("bakery", "面包点心", ("糕", "饼", "面包", "月饼", "点心", "酥")),
    ("pasta", "面食", ("面条", "挂面", "米粉", "粉丝", "米线")),
    ("spice", "香料", ("花椒", "辣椒", "胡椒", "八角", "香料", "生姜", "大蒜")),
    ("nut", "坚果", ("核桃", "板栗", "腰果", "杏仁", "榛子", "松子", "莲子")),
    ("fruit", "水果", ("苹果", "梨", "桃", "葡萄", "柑", "橘", "橙", "柚", "枣", "柿", "荔枝", "龙眼", "芒果", "香蕉", "西瓜", "草莓", "蓝莓", "樱桃", "杏", "李", "枇杷", "猕猴桃", "桑椹", "杨梅", "石榴", "柠檬")),
    ("vegetable", "蔬菜", ("黄瓜", "南瓜", "冬瓜", "丝瓜", "苦瓜", "大葱", "葱", "菜", "笋", "薯", "芋", "萝卜", "莲藕", "菌", "菇", "木耳")),
    ("pulse", "豆类", ("豆",)),
]


def squash(text: str) -> str:
    text = PAGE.sub("", text)
    text = text.replace("\u3000", "")
    text = re.sub(r"(?<=[\u4e00-\u9fff])[ \t]*\n[ \t]*(?=[\u4e00-\u9fff])", "", text)
    text = re.sub(r"(?<=[\u4e00-\u9fff])[ \t]+(?=[\u4e00-\u9fff])", "", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def between(body: str, start: str, stops: tuple[str, ...]) -> str:
    match = re.search(start, body)
    if not match:
        return ""
    rest = body[match.end() :]
    cuts = []
    for stop in stops:
        found = re.search(stop, rest)
        if found:
            cuts.append(found.start())
    chunk = rest[: min(cuts)] if cuts else rest
    return chunk.strip(" \n。")


def classify(name: str) -> tuple[str, str]:
    for key, group, words in RULES:
        if any(word in name for word in words):
            return key, group
    return "other_food", "其他食物"


def parse_blocks(text: str, source_url: str, notice: str) -> list[dict]:
    text = text.replace("\r\n", "\n")
    matches = list(HEAD.finditer(text))
    rows = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = squash(text[match.end() : end])
        if "五、专用标志" not in body and "五、专用标志使用" not in body:
            continue
        title = squash(match.group(2)).strip()
        name = between(body, r"一、地理标志产品名称", (r"二、申请",))
        name = name.replace("。", "").strip() or title
        area = between(body, r"三、产地范围", (r"四、质量要求", r"四、技术要求"))
        method = between(body, r"四、(?:质量|技术)要求", (r"五、专用标志",))
        if len(area) < 8 or len(method) < 20:
            continue
        cat, group = classify(name)
        rows.append(
            {
                "id": f"CN-{notice}-{int(match.group(1)):04d}",
                "names": [name],
                "category": cat,
                "group": group,
                "source": "cnipa",
                "countries": ["cn"],
                "status": "REGISTERED",
                "geographical_area": area,
                "method": method,
                "extract_status": "ok",
                "text_source": "保护要求",
                "notice": notice,
                "source_url": source_url,
            }
        )
    return rows


def load_text(path: Path, is_pdf: bool) -> str:
    if is_pdf:
        import pymupdf

        doc = pymupdf.open(path)
        text = "\n".join(page.get_text() for page in doc)
    else:
        text = path.read_text(encoding="utf-8")
    text = text.replace("\r\n", "\n")
    text = re.sub(r"(?m)^(\d+)\.\s*\n(?=\S{1,40}地理标志产品保护要求)", r"\1. ", text)
    return text


def main() -> None:
    rows = []
    seen = set()
    jobs = []
    pdf = ROOT / "_cnipa_646.pdf"
    if pdf.exists():
        jobs.append((pdf, "https://img.cta.org.cn/sbxh/ldjh/202510/W020251013366027608974.pdf", "646", True))
    for arg in sys.argv[1:]:
        notice, path = arg.split("=", 1)
        jobs.append((Path(path), "", notice, path.lower().endswith(".pdf")))
    for path, url, notice, is_pdf in jobs:
        if not path.exists():
            print("missing", path)
            continue
        text = load_text(path, is_pdf)
        parsed = parse_blocks(text, url, notice)
        print(path.name, "parsed", len(parsed))
        for row in parsed:
            key = row["names"][0]
            if key in seen:
                continue
            seen.add(key)
            rows.append(row)
    with OUT.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("wrote", len(rows), OUT)


if __name__ == "__main__":
    main()
