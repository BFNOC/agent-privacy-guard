#!/usr/bin/env python3
"""Rebuild the public literal list from a local, pinned province-city-china release."""
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
# uiwjs/province-city-china a708f0df0ebdb68f09f5fcf6345367f7d5e9a7dc, packages/core/dist
files = {
    "province": "3d948be48e7409b439b26ae80be07bc2820f325a642e8bff73901e256886148a",
    "city": "dcaebf9dc693310f633ef86cae6ef38e0034fb82ba779c48be4659ac9e322234",
    "area": "8dd1610533a2471598a6894a41c8017123d0d07bfdbc16d2bc486e7d91e82f8b",
}
names = set("中华人民共和国 中国 中国大陆 内蒙古 广西 西藏 宁夏 新疆 香港 澳门 台湾 港澳台 台北市 新北市 台中市 台南市 高雄市 桃园市".split())
# Only shorten reviewed districts. Bare words such as 和平 are ambiguous.
district_aliases = {"大兴区"}
generic = set("城区 矿区 郊区 东区 西区".split())
for level, digest in files.items():
    data = (Path(sys.argv[1]) / (level + ".min.json")).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        sys.exit("Unexpected dataset: " + level)
    for item in json.loads(data):
        name = item["n"]
        if "-" in name or name in generic:
            continue
        names.add(name)
        if level == "area" and name in district_aliases:
            names.add(name.removesuffix("区"))
        if level != "area":
            alias = re.sub(r"省$|市$|地区$|特别行政区$", "", name)
            if alias.endswith("自治州"):
                alias = re.split("朝鲜族|土家族|藏族|彝族|布依族|苗族|壮族|傣族|哈尼族|傈僳族|回族|蒙古|柯尔克孜|哈萨克", alias)[0]
            if len(alias) >= 2:
                names.add(alias)
if not all(re.fullmatch(r"[\u3400-\u9fff]{2,24}", s) for s in names):
    sys.exit("Unexpected place name")
# Longest match first within each first-rune bucket.
(ROOT / "regions.txt").write_text("".join(s+"\n" for s in sorted(names,key=lambda s:(s[0],-len(s),s))),encoding="utf-8")
