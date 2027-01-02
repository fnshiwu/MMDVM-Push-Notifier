import os
import re
import mmap
import logging
from functools import lru_cache
from typing import Dict, Tuple

# One row per country: (flag, Chinese name, "English|alias|...").
# 单一国家表：中英文映射与反向查找均由此生成。
_COUNTRIES = (
    ("🇨🇳", "中国", "China"),
    ("🇭🇰", "中国香港", "Hong Kong"),
    ("🇲🇴", "中国澳门", "Macao"),
    ("🇹🇼", "中国台湾", "Taiwan"),
    ("🇯🇵", "日本", "Japan"),
    ("🇰🇷", "韩国", "Korea"),
    ("🇰🇷", "韩国", "South Korea"),
    ("🇰🇵", "朝鲜", "North Korea"),
    ("🇹🇭", "泰国", "Thailand"),
    ("🇸🇬", "新加坡", "Singapore"),
    ("🇲🇾", "马来西亚", "Malaysia"),
    ("🇮🇩", "印度尼西亚", "Indonesia"),
    ("🇵🇭", "菲律宾", "Philippines"),
    ("🇻🇳", "越南", "Vietnam"),
    ("🇮🇳", "印度", "India"),
    ("🇵🇰", "巴基斯坦", "Pakistan"),
    ("🇱🇰", "斯里兰卡", "Sri Lanka"),
    ("🇧🇩", "孟加拉国", "Bangladesh"),
    ("🇳🇵", "尼泊尔", "Nepal"),
    ("🇲🇳", "蒙古", "Mongolia"),
    ("🇦🇪", "阿联酋", "United Arab Emirates|UAE"),
    ("🇸🇦", "沙特", "Saudi Arabia"),
    ("🇮🇱", "以色列", "Israel"),
    ("🇹🇷", "土耳其", "Turkey"),
    ("🇮🇷", "伊朗", "Iran"),
    ("🇮🇶", "伊拉克", "Iraq"),
    ("🇰🇼", "科威特", "Kuwait"),
    ("🇴🇲", "阿曼", "Oman"),
    ("🇶🇦", "卡塔尔", "Qatar"),
    ("🇯🇴", "约旦", "Jordan"),
    ("🇱🇧", "黎巴嫩", "Lebanon"),
    ("🇰🇿", "哈萨克斯坦", "Kazakhstan"),
    ("🇺🇿", "乌兹别克斯坦", "Uzbekistan"),
    ("🇬🇧", "英国", "United Kingdom|UK"),
    ("🇩🇪", "德国", "Germany"),
    ("🇫🇷", "法国", "France"),
    ("🇮🇹", "意大利", "Italy"),
    ("🇪🇸", "西班牙", "Spain"),
    ("🇵🇹", "葡萄牙", "Portugal"),
    ("🇷🇺", "俄罗斯", "Russia|Russian Federation"),
    ("🇳🇱", "荷兰", "Netherlands"),
    ("🇧🇪", "比利时", "Belgium"),
    ("🇨🇭", "瑞士", "Switzerland"),
    ("🇦🇹", "奥地利", "Austria"),
    ("🇸🇪", "瑞典", "Sweden"),
    ("🇳🇴", "挪威", "Norway"),
    ("🇩🇰", "丹麦", "Denmark"),
    ("🇫🇮", "芬兰", "Finland"),
    ("🇵🇱", "波兰", "Poland"),
    ("🇨🇿", "捷克", "Czech Republic|Czechia"),
    ("🇭🇺", "匈牙利", "Hungary"),
    ("🇬🇷", "希腊", "Greece"),
    ("🇮🇪", "爱尔兰", "Ireland"),
    ("🇷🇴", "罗马尼亚", "Romania"),
    ("🇧🇬", "保加利亚", "Bulgaria"),
    ("🇺🇦", "乌克兰", "Ukraine"),
    ("🇧🇾", "白俄罗斯", "Belarus"),
    ("🇸🇰", "斯洛伐克", "Slovakia"),
    ("🇭🇷", "克罗地亚", "Croatia"),
    ("🇷🇸", "塞尔维亚", "Serbia"),
    ("🇸🇮", "斯洛文尼亚", "Slovenia"),
    ("🇪🇪", "爱沙尼亚", "Estonia"),
    ("🇱🇻", "拉脱维亚", "Latvia"),
    ("🇱🇹", "立陶宛", "Lithuania"),
    ("🇮🇸", "冰岛", "Iceland"),
    ("🇱🇺", "卢森堡", "Luxembourg"),
    ("🇲🇨", "摩纳哥", "Monaco"),
    ("🇨🇾", "塞浦路斯", "Cyprus"),
    ("🇲🇹", "马耳他", "Malta"),
    ("🇺🇸", "美国", "United States|USA"),
    ("🇨🇦", "加拿大", "Canada"),
    ("🇲🇽", "墨西哥", "Mexico"),
    ("🇨🇺", "古巴", "Cuba"),
    ("🇯🇲", "牙买加", "Jamaica"),
    ("🇵🇷", "波多黎各", "Puerto Rico"),
    ("🇩🇴", "多米尼加", "Dominican Republic"),
    ("🇨🇷", "哥斯达黎加", "Costa Rica"),
    ("🇵🇦", "巴拿马", "Panama"),
    ("🇬🇹", "危地马拉", "Guatemala"),
    ("🇭🇳", "洪都拉斯", "Honduras"),
    ("🇧🇷", "巴西", "Brazil"),
    ("🇦🇷", "阿根廷", "Argentina"),
    ("🇨🇱", "智利", "Chile"),
    ("🇨🇴", "哥伦比亚", "Colombia"),
    ("🇵🇪", "秘鲁", "Peru"),
    ("🇻🇪", "委内瑞拉", "Venezuela"),
    ("🇺🇾", "乌拉圭", "Uruguay"),
    ("🇵🇾", "巴拉圭", "Paraguay"),
    ("🇪🇨", "厄瓜多尔", "Ecuador"),
    ("🇧🇴", "玻利维亚", "Bolivia"),
    ("🇦🇺", "澳大利亚", "Australia"),
    ("🇳🇿", "新西兰", "New Zealand"),
    ("🇫🇯", "斐济", "Fiji"),
    ("🇵🇬", "巴布亚新几内亚", "Papua New Guinea"),
    ("🇿🇦", "南非", "South Africa"),
    ("🇪🇬", "埃及", "Egypt"),
    ("🇳🇬", "尼日利亚", "Nigeria"),
    ("🇰🇪", "肯尼亚", "Kenya"),
    ("🇲🇦", "摩洛哥", "Morocco"),
    ("🇩🇿", "阿尔及利亚", "Algeria"),
    ("🇪🇹", "埃塞俄比亚", "Ethiopia"),
    ("🇬🇭", "加纳", "Ghana"),
    ("🇹🇿", "坦桑尼亚", "Tanzania"),
    ("🇺🇬", "乌干达", "Uganda"),
    ("🇲🇺", "毛里求斯", "Mauritius"),
    ("🇸🇨", "塞舌尔", "Seychelles"),
)

geo_map_cn: Dict[str, str] = {}
geo_map_en: Dict[str, str] = {}
_KEY_BY_CN: Dict[str, str] = {}
for _flag, _cn, _names in _COUNTRIES:
    _canonical = _names.split("|")[0]
    for _name in _names.split("|"):
        geo_map_cn[_name] = f"{_flag} {_cn}"
        geo_map_en[_name] = f"{_flag} {_canonical}"
    _KEY_BY_CN.setdefault(_cn, _canonical)  # "韩国" -> "Korea"

# Chinese character ranges: CJK Unified, Extension A, Compatibility | 中文区间
_CJK_RE = re.compile(r'[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff]')


def _contains_chinese(text: str) -> bool:
    """Check if text contains Chinese characters | 检查文本是否包含中文字符"""
    return _CJK_RE.search(text) is not None


def resolve_loc(city: str, state: str, country: str) -> Tuple[str, str]:
    """Resolve location to bilingual format | 解析地理位置为双语格式"""
    if _contains_chinese(country):
        # Reverse lookup, with or without the flag emoji | 反向查找，带不带国旗都能匹配
        key = _KEY_BY_CN.get(country.split()[-1])
        country_cn = geo_map_cn[key] if key else country
        country_en = geo_map_en[key] if key else country
    else:
        country_cn = geo_map_cn.get(country, country)
        country_en = geo_map_en.get(country, country)
    loc_en = f"{city}, {state} ({country_en})" if city or state else country_en
    loc_cn = f"{city}, {state} ({country_cn})" if city or state else country_cn
    return loc_en, loc_cn

def _lookup(id_file: str, callsign: str) -> Dict[str, str]:
    """Lookup callsign info ; mtime is part of the cache key | 文件修改时间作为缓存键，文件一改即失效"""
    try:
        mtime = os.path.getmtime(id_file)
    except OSError:
        mtime = 0

    # Return a copy: the LRU keeps one shared dict per key, callers must not
    # mutate cached state. 返回副本，调用方不能改到缓存里的共享字典。
    return dict(_lookup_cached(id_file, callsign, mtime))

@lru_cache(maxsize=4096)
def _lookup_cached(id_file: str, callsign: str, mtime: float) -> Dict[str, str]:
    """Cached lookup with mtime-based invalidation | 带 mtime 失效的缓存查找"""
    default_result = {"name": "", "loc_en": "Unknown", "loc_cn": "未知"}

    try:
        file_size = os.path.getsize(id_file)
        if file_size == 0:
            return default_result

        # Use context managers for automatic resource cleanup | 使用上下文管理器自动清理资源
        with open(id_file, "rb") as f:
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                query = f",{callsign},".encode("utf-8")
                # The callsign is field #1, so the match must sit exactly at the
                # first comma of a line. A bare find() would also hit a name or
                # city that happens to contain ",CALL,".
                # 呼号是第 2 个字段，匹配点必须正好是该行第一个逗号；否则
                # 姓名/城市里出现的同串会误命中。
                idx = mm.find(query)
                line_bytes = None
                while idx != -1:
                    start = mm.rfind(b"\n", 0, idx) + 1
                    if mm.find(b",", start, idx) == -1:
                        end = mm.find(b"\n", idx)
                        if end == -1:
                            end = len(mm)
                        line_bytes = mm[start:end]
                        break
                    idx = mm.find(query, idx + 1)
                if line_bytes is None:
                    return dict(default_result)

                try:
                    line = line_bytes.decode("utf-8")
                except UnicodeDecodeError as e:
                    # Log decode error with details | 记录解码错误详情
                    logging.getLogger(__name__).debug(
                        f"UTF-8 decode failed at position {e.start}-{e.end}, "
                        f"falling back to gb18030: {e.reason}"
                    )
                    line = line_bytes.decode("gb18030", errors="replace")

                parts = line.split(",")
                first_name = parts[2].strip() if len(parts) > 2 else ""
                last_name = parts[3].strip() if len(parts) > 3 else ""
                city = parts[4].strip().title() if len(parts) > 4 else ""
                state = parts[5].strip().upper() if len(parts) > 5 else ""
                country = parts[6].strip() if len(parts) > 6 else ""
                loc_en, loc_cn = resolve_loc(city, state, country)
                full_name = f"{first_name} {last_name}".strip().upper()
                name_part = f" ({full_name})" if full_name else ""
                return {"name": name_part, "loc_en": loc_en, "loc_cn": loc_cn}

    except (OSError, ValueError) as e:
        logging.getLogger(__name__).debug(f"Lookup error for {callsign}: {e}")
        return default_result
    except Exception as e:
        logging.getLogger(__name__).error(f"Unexpected error in lookup for {callsign}: {e}")
        return default_result

class Identity:
    """Callsign identity lookup service | 呼号身份查询服务"""
    def __init__(self, id_file: str):
        self.id_file = id_file
    def get_info(self, callsign: str) -> Dict[str, str]:
        """Get callsign information | 获取呼号信息"""
        return _lookup(self.id_file, callsign)
