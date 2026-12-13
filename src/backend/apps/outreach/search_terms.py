"""搜索用的当地语言词：业务员选的英文词 → 对方国家的人实际搜索用的说法。

英文照存照搜；真正搜索时把当地说法一起交给 AI。
- 词从哪来：人工改过的 > 知识库「重点市场」页里客户整理的词 > AI 第一次用到时翻好存下（之后不再花钱）。
- 语言跟着国家走；多语言国家（瑞士、比利时、加拿大……）带上几种语言；英语国家不翻。
"""
import logging
import re

from apps.ai_gateway.llm.base import LLMError, LLMRequest

logger = logging.getLogger(__name__)

TASK = "outreach.search_terms"
PROMPT_VERSION = "search-terms-1"
MAX_TERMS = 3
MAX_TERM_LENGTH = 60

# 语言代码 → （英文名, 中文名）；顺序 = 搜索设置里下拉的顺序
LANGUAGES = {
    "de": ("German", "德语"), "ja": ("Japanese", "日语"), "ru": ("Russian", "俄语"), "pt": ("Portuguese", "葡萄牙语"),
    "es": ("Spanish", "西班牙语"), "fr": ("French", "法语"), "it": ("Italian", "意大利语"), "nl": ("Dutch", "荷兰语"),
    "pl": ("Polish", "波兰语"), "ko": ("Korean", "韩语"), "zh": ("Chinese", "中文"), "ar": ("Arabic", "阿拉伯语"),
    "tr": ("Turkish", "土耳其语"), "sv": ("Swedish", "瑞典语"), "da": ("Danish", "丹麦语"), "no": ("Norwegian", "挪威语"),
    "fi": ("Finnish", "芬兰语"), "is": ("Icelandic", "冰岛语"), "cs": ("Czech", "捷克语"), "sk": ("Slovak", "斯洛伐克语"),
    "hu": ("Hungarian", "匈牙利语"), "ro": ("Romanian", "罗马尼亚语"), "bg": ("Bulgarian", "保加利亚语"),
    "el": ("Greek", "希腊语"), "hr": ("Croatian", "克罗地亚语"), "sl": ("Slovenian", "斯洛文尼亚语"),
    "sr": ("Serbian", "塞尔维亚语"), "mk": ("Macedonian", "马其顿语"), "sq": ("Albanian", "阿尔巴尼亚语"),
    "et": ("Estonian", "爱沙尼亚语"), "lv": ("Latvian", "拉脱维亚语"), "lt": ("Lithuanian", "立陶宛语"),
    "uk": ("Ukrainian", "乌克兰语"), "ka": ("Georgian", "格鲁吉亚语"), "hy": ("Armenian", "亚美尼亚语"),
    "az": ("Azerbaijani", "阿塞拜疆语"), "uz": ("Uzbek", "乌兹别克语"), "mn": ("Mongolian", "蒙古语"),
    "th": ("Thai", "泰语"), "vi": ("Vietnamese", "越南语"), "id": ("Indonesian", "印尼语"), "ms": ("Malay", "马来语"),
    "km": ("Khmer", "高棉语"), "my": ("Burmese", "缅甸语"), "lo": ("Lao", "老挝语"), "bn": ("Bengali", "孟加拉语"),
    "ne": ("Nepali", "尼泊尔语"), "he": ("Hebrew", "希伯来语"),
}

# 国家 → 搜索时要带上的语言（没列的 = 只用英文）
COUNTRY_LANGUAGES = {
    "DE": ["de"], "AT": ["de"], "CH": ["de", "fr", "it"], "LU": ["fr", "de"], "FR": ["fr"], "BE": ["nl", "fr"],
    "NL": ["nl"], "IT": ["it"], "ES": ["es"], "PT": ["pt"], "DK": ["da"], "SE": ["sv"], "NO": ["no"], "FI": ["fi"],
    "IS": ["is"], "PL": ["pl"], "CZ": ["cs"], "SK": ["sk"], "HU": ["hu"], "SI": ["sl"], "HR": ["hr"], "RS": ["sr"],
    "BA": ["hr", "sr"], "ME": ["sr"], "MK": ["mk"], "AL": ["sq"], "RO": ["ro"], "MD": ["ro"], "BG": ["bg"], "GR": ["el"],
    "CY": ["el"], "EE": ["et"], "LV": ["lv"], "LT": ["lt"], "BY": ["ru"], "UA": ["uk", "ru"], "RU": ["ru"], "TR": ["tr"],
    "GE": ["ka"], "AM": ["hy"], "AZ": ["az"], "KZ": ["ru"], "UZ": ["uz", "ru"], "KG": ["ru"], "MN": ["mn"],
    "CA": ["fr"], "MX": ["es"], "BR": ["pt"], "AR": ["es"], "CL": ["es"], "CO": ["es"], "PE": ["es"], "EC": ["es"],
    "UY": ["es"], "PY": ["es"], "BO": ["es"], "VE": ["es"], "CR": ["es"], "PA": ["es"], "GT": ["es"], "DO": ["es"],
    "PR": ["es"], "JP": ["ja"], "KR": ["ko"], "CN": ["zh"], "HK": ["zh"], "MO": ["zh"], "TW": ["zh"],
    "MY": ["ms"], "TH": ["th"], "VN": ["vi"], "ID": ["id"], "KH": ["km"], "MM": ["my"], "LA": ["lo"], "BN": ["ms"],
    "BD": ["bn"], "NP": ["ne"],
    "AE": ["ar"], "SA": ["ar"], "QA": ["ar"], "KW": ["ar"], "BH": ["ar"], "OM": ["ar"], "JO": ["ar"], "LB": ["ar", "fr"],
    "IQ": ["ar"], "IL": ["he"], "EG": ["ar"], "MA": ["ar", "fr"], "DZ": ["ar", "fr"], "TN": ["ar", "fr"], "LY": ["ar"],
    "CI": ["fr"], "SN": ["fr"], "CM": ["fr"], "AO": ["pt"], "MZ": ["pt"], "MU": ["fr"],
}

# 知识库「重点市场」页（客户整理的五大市场本地词）对应到英文词
KB_TERMS = {
    "de": {
        "camping chair": ["Campingstuhl"], "folding camping chair": ["Campingstuhl"], "folding chair": ["Klappstuhl"],
        "camping bed": ["Feldbett"], "camping cot": ["Feldbett"], "folding bed": ["Feldbett"],
        "garden swing": ["Hollywoodschaukel"], "garden umbrella": ["Sonnenschirm"], "patio umbrella": ["Sonnenschirm"],
        "folding wagon": ["Bollerwagen"], "importer": ["Importeur"], "wholesale distributor": ["Großhändler"],
        "wholesaler": ["Großhändler"],
    },
    "ja": {
        "camping chair": ["キャンプチェア"], "folding camping chair": ["キャンプチェア"], "folding chair": ["折りたたみチェア"],
        "camping bed": ["キャンプコット"], "camping cot": ["キャンプコット"], "gazebo": ["ガゼボ"],
        "folding wagon": ["アウトドアワゴン"], "importer": ["輸入商社"], "wholesale distributor": ["卸売会社"],
        "wholesaler": ["卸売会社"],
    },
    "ru": {
        "camping chair": ["кемпинговое кресло"], "folding camping chair": ["кемпинговое кресло"],
        "folding chair": ["складной стул"], "camping bed": ["раскладушка"], "camping cot": ["раскладушка"],
        "folding bed": ["раскладушка"], "garden swing": ["садовые качели"], "importer": ["импортер"],
        "distributor": ["дистрибьютор"], "wholesale distributor": ["оптовик"], "wholesaler": ["оптовик"],
    },
    "pt": {
        "camping chair": ["cadeira de camping dobrável"], "folding camping chair": ["cadeira de camping dobrável"],
        "camping bed": ["cama de camping"], "folding table": ["mesa dobrável"], "garden umbrella": ["guarda-sol"],
        "beach umbrella": ["guarda-sol"], "importer": ["importador"], "distributor": ["distribuidor"],
        "wholesale distributor": ["atacadista"], "wholesaler": ["atacadista"],
    },
}

SYSTEM = """You help a Chinese outdoor-furniture manufacturer search the web for B2B buyers abroad.
For each English search word, give 1 to 3 words or short phrases that people in the target language actually type when
searching for that product, or that companies of that kind use to describe themselves (the common trade or shop term,
not a literal dictionary translation). Use the native script of the language. If locals simply use the English word,
include it. No explanations, no brand names."""

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["terms"],
    "properties": {"terms": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["english", "local"],
        "properties": {"english": {"type": "string"}, "local": {"type": "array", "items": {"type": "string"}}},
    }}},
}


def key(word: str) -> str:
    return " ".join(str(word).split()).lower()


def clean_terms(values) -> list[str]:
    result = []
    for value in values or []:
        term = " ".join(str(value).split())[:MAX_TERM_LENGTH].strip(" ,;")
        if term and term.lower() not in {item.lower() for item in result}:
            result.append(term)
    return result


def split_words(text: str) -> list[str]:
    seen, words = set(), []
    for word in (text or "").split(","):
        word = " ".join(word.split())
        if word and key(word) not in seen:
            seen.add(key(word))
            words.append(word)
    return words


def language_options() -> list[dict]:
    used = {language for languages in COUNTRY_LANGUAGES.values() for language in languages}
    return [{"value": code, "en": english, "zh": chinese} for code, (english, chinese) in LANGUAGES.items() if code in used]


def saved(language: str, words: list[str]) -> dict:
    """{英文词小写: 词表行}，只查数据库。"""
    from .models import LocalSearchTerm

    rows = LocalSearchTerm.objects.filter(language=language, english_key__in=[key(word) for word in words])
    return {row.english_key: row for row in rows}


def lookup(language: str, words: list[str]) -> dict[str, tuple[list[str], str]]:
    """{英文词: (当地说法, 来源)}，来源 MANUAL / AI / KB / 空（还没有）。"""
    rows = saved(language, words)
    kb = KB_TERMS.get(language, {})
    result = {}
    for word in words:
        row = rows.get(key(word))
        if row is not None:
            result[word] = (list(row.terms), row.source)
        elif key(word) in kb:
            result[word] = (list(kb[key(word)]), "KB")
        else:
            result[word] = ([], "")
    return result


def translate(language: str, words: list[str], llm) -> dict[str, list[str]]:
    """一次 AI 调用翻一批词；返回 {英文词: 当地说法}，没翻出来的不在里面。"""
    if not words:
        return {}
    english, _ = LANGUAGES.get(language, (language, ""))
    user = f"Target language: {english} ({language}).\nEnglish search words:\n" + "\n".join(f"- {word}" for word in words)
    response = llm.complete_json(LLMRequest(task=TASK, system=SYSTEM, user=user, schema=SCHEMA,
                                            prompt_version=PROMPT_VERSION, max_tokens=200 + 60 * len(words)))
    wanted = {key(word): word for word in words}
    result = {}
    for item in response.data.get("terms") or []:
        word = wanted.get(key(item.get("english", "")))
        terms = clean_terms(item.get("local"))[:MAX_TERMS]
        if word and terms and not any(re.search(r"[{}<>]", term) for term in terms):
            result[word] = terms
    return result


def ensure(language: str, words: list[str], llm, employee=None) -> dict[str, list[str]]:
    """拿到这些词在这个语言里的说法；没有的让 AI 翻好存下（只翻一次）。AI 出错就用已有的。"""
    from .models import LocalSearchTerm, SearchTermSource

    found = lookup(language, words)
    missing = [word for word, (_terms, source) in found.items() if not source]
    if missing and llm is not None and language in LANGUAGES:
        try:
            translated = translate(language, missing, llm)
        except (LLMError, ValueError, KeyError, TypeError) as exc:
            logger.warning("搜索词翻译失败（%s）：%s", language, exc)
            translated = {}
        for word, terms in translated.items():
            row, created = LocalSearchTerm.objects.get_or_create(
                language=language, english_key=key(word),
                defaults={"english": word, "terms": terms, "source": SearchTermSource.AI, "updated_by_employee": employee})
            found[word] = (list(row.terms), row.source)
    return {word: terms for word, (terms, _source) in found.items() if terms}


def for_run(run, llm) -> dict[str, dict[str, list[str]]]:
    """这次搜索要带上的当地词：{语言: {英文词: [当地说法]}}。"""
    words = split_words(run.product) + [word for word in split_words(run.buyer_type)
                                        if key(word) not in {key(item) for item in split_words(run.product)}]
    result = {}
    for language in COUNTRY_LANGUAGES.get(run.market, []):
        terms = ensure(language, words, llm)
        if terms:
            result[language] = terms
    return result


def prompt_lines(search_terms: dict) -> list[str]:
    lines = []
    for language, words in (search_terms or {}).items():
        english, _ = LANGUAGES.get(language, (language, ""))
        for word, terms in words.items():
            if terms:
                lines.append(f"- {word} ({english}): {', '.join(terms)}")
    if not lines:
        return []
    return ["Search with these local terms as well as the English ones (words people in this country actually use):", *lines]
