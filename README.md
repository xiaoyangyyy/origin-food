# 产地食物与非物质文化遗产 · Origin Food

这个仓库收录两类官方名录。想查某种食品的产地范围、生产方法或注册信息，请从**地理标志**开始。想查一项文化实践的入选年份、申报国和项目介绍，请从 **UNESCO 非遗名录**开始。

| 入口 | 记录单位 | 内容 |
| --- | --- | --- |
| [地理标志与产地食品](origin-food/README.md) | 某个登记册中的一条产品记录 | 欧盟、中国、日本、印度、里斯本体系及其他地区的登记资料，保留原文 |
| [非物质文化遗产](ich/README.md) | UNESCO 名录中的一个项目 | 2008–2025 年列入的 849 个项目，涵盖食品以外的各类文化实践 |

## 查找产区和做法

[欧盟 eAmbrosia](origin-food/gi.jsonl) 收录 3,765 条已注册食品记录。其中 1,259 条同时提取到产区和做法，465 条只提取到其中一段。用 `geographical_area` 查看产区，`method` 查看生产方法，`extract_status` 查看提取状态。字段缺失时可回到登记文件核对。

其他常用入口包括[中国保护要求](origin-food/china.jsonl)、[日本产品摘要](origin-food/japan.jsonl)、[印度注册名录](origin-food/india.jsonl)和[里斯本登记资料](origin-food/lisbon.jsonl)。同一产品可能出现在多个登记册，合并时保留 `source` 和原始标识。

## 查找文化遗产项目

[unesco.jsonl](ich/unesco.jsonl) 包含代表作名录 716 项、急需保护名录 90 项、优秀保护实践名册 43 项。可按 `year`、`list` 和 `countries` 筛选，原始项目页见 `source_url`。联合申报项目会列出多个国家，按国家展开后求和会重复计算项目。

## 示例：统计有完整产区和做法的欧盟记录

JSONL 文件每行一个 JSON 对象。在仓库根目录运行以下代码。

```python
import json

with open("origin-food/gi.jsonl", encoding="utf-8-sig") as f:
    print(sum(json.loads(line)["extract_status"] == "ok" for line in f))  # 1259
```

地理标志登记和非遗入选各有独立的认定程序。名称相似只能作为关联线索，跨库匹配还需核对地区、原始名称和官方说明。各来源的范围与使用条件见上方两份子目录说明。
