"""国家名称 → ISO 两位代码（导入名单用）。只收常见目标市场；认不出的保持空，由人补。"""
import re
import unicodedata

_NAMES = {
    "DE": ["germany", "deutschland", "德国", "allemagne", "alemania", "germania"],
    "AT": ["austria", "österreich", "osterreich", "奥地利"],
    "CH": ["switzerland", "schweiz", "suisse", "svizzera", "瑞士"],
    "FR": ["france", "法国", "frankreich", "francia"],
    "IT": ["italy", "italia", "意大利", "italien"],
    "ES": ["spain", "españa", "espana", "西班牙", "spanien"],
    "PT": ["portugal", "葡萄牙"],
    "NL": ["netherlands", "the netherlands", "holland", "nederland", "荷兰"],
    "BE": ["belgium", "belgië", "belgie", "belgique", "比利时"],
    "LU": ["luxembourg", "卢森堡"],
    "GB": ["united kingdom", "uk", "u.k.", "great britain", "britain", "england", "scotland", "wales", "英国"],
    "IE": ["ireland", "爱尔兰"],
    "DK": ["denmark", "danmark", "丹麦"],
    "SE": ["sweden", "sverige", "瑞典"],
    "NO": ["norway", "norge", "挪威"],
    "FI": ["finland", "suomi", "芬兰"],
    "IS": ["iceland", "冰岛"],
    "PL": ["poland", "polska", "波兰"],
    "CZ": ["czech republic", "czechia", "česko", "捷克"],
    "SK": ["slovakia", "斯洛伐克"],
    "HU": ["hungary", "匈牙利"],
    "SI": ["slovenia", "斯洛文尼亚"],
    "HR": ["croatia", "克罗地亚"],
    "RO": ["romania", "罗马尼亚"],
    "BG": ["bulgaria", "保加利亚"],
    "GR": ["greece", "希腊"],
    "CY": ["cyprus", "塞浦路斯"],
    "MT": ["malta", "马耳他"],
    "EE": ["estonia", "爱沙尼亚"],
    "LV": ["latvia", "拉脱维亚"],
    "LT": ["lithuania", "立陶宛"],
    "TR": ["turkey", "türkiye", "turkiye", "土耳其"],
    "US": ["united states", "united states of america", "usa", "u.s.a.", "us", "u.s.", "america", "美国"],
    "CA": ["canada", "加拿大"],
    "MX": ["mexico", "méxico", "墨西哥"],
    "BR": ["brazil", "brasil", "巴西"],
    "AR": ["argentina", "阿根廷"],
    "CL": ["chile", "智利"],
    "CO": ["colombia", "哥伦比亚"],
    "PE": ["peru", "秘鲁"],
    "AU": ["australia", "澳大利亚", "澳洲"],
    "NZ": ["new zealand", "新西兰"],
    "JP": ["japan", "日本"],
    "KR": ["south korea", "korea", "republic of korea", "韩国"],
    "SG": ["singapore", "新加坡"],
    "MY": ["malaysia", "马来西亚"],
    "TH": ["thailand", "泰国"],
    "VN": ["vietnam", "viet nam", "越南"],
    "ID": ["indonesia", "印度尼西亚", "印尼"],
    "PH": ["philippines", "菲律宾"],
    "IN": ["india", "印度"],
    "AE": ["united arab emirates", "uae", "u.a.e.", "dubai", "阿联酋"],
    "SA": ["saudi arabia", "ksa", "沙特", "沙特阿拉伯"],
    "QA": ["qatar", "卡塔尔"],
    "KW": ["kuwait", "科威特"],
    "BH": ["bahrain", "巴林"],
    "OM": ["oman", "阿曼"],
    "IL": ["israel", "以色列"],
    "EG": ["egypt", "埃及"],
    "ZA": ["south africa", "南非"],
    "MA": ["morocco", "摩洛哥"],
    "CN": ["china", "中国", "prc"],
    "HK": ["hong kong", "香港"],
    "TW": ["taiwan", "台湾"],
    "RU": ["russia", "russian federation", "俄罗斯"],
    "UA": ["ukraine", "乌克兰"],
}
_LOOKUP = {name: code for code, names in _NAMES.items() for name in names}
_CODES = set(_NAMES)


def _clean(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "").strip().lower()
    return re.sub(r"\s+", " ", value)


def country_code(value: str) -> str:
    """「Germany」「德国」「DE」「de」都返回 DE；认不出返回空串。"""
    cleaned = _clean(value)
    if not cleaned:
        return ""
    if cleaned in _LOOKUP:
        return _LOOKUP[cleaned]
    if len(cleaned) == 2 and cleaned.isalpha():
        code = cleaned.upper()
        return "GB" if code == "UK" else code
    stripped = cleaned.strip(" .")
    return _LOOKUP.get(stripped, "")
