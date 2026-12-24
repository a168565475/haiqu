"""采购岗位在各国的叫法（M8-T6）：找关键人时告诉 AI，也用来认查到的人是不是关键人。

来源：资料包「客户开发」references/buyer-titles.md，10 种语言。
"""
import unicodedata

from . import search_terms

LOCAL_TITLES = {
    "de": ["Einkaufsleiter", "Einkäufer", "Beschaffungsmanager", "Importmanager"],
    "fr": ["Responsable Achats", "Acheteur", "Directeur Achats", "Approvisionneur"],
    "es": ["Gerente de Compras", "Comprador", "Director de Adquisiciones", "Jefe de Importación"],
    "it": ["Responsabile Acquisti", "Buyer", "Direttore Approvvigionamenti"],
    "ja": ["購買マネージャー", "バイヤー", "仕入れ担当", "調達部長"],
    "ko": ["구매 매니저", "바이어", "소싱 매니저", "수입 담당"],
    "pt": ["Gerente de Compras", "Comprador", "Diretor de Suprimentos"],
    "nl": ["Inkoopmanager", "Inkoper", "Import Manager"],
    "pl": ["Kierownik Zakupów", "Kupiec", "Dyrektor ds. Zakupów"],
    "ru": ["Менеджер по закупкам", "Баер", "Директор по закупкам"],
}

# 职位里有这些字就算关键人（小写，按包含判断）
DECISION_WORDS = (
    "purchas", "buyer", "buying", "procure", "sourcing", "category", "supply chain", "import manager", "importmanager", "vendor management",
    "merchandis", "product manager", "head of product",
    "owner", "founder", "ceo", "chief executive", "managing director", "general manager", "president", "geschäftsführer", "inhaber",
    "einkauf", "einkäuf", "beschaffung", "acheteur", "achat", "approvisionn", "compras", "comprador", "adquisicion", "importaci",
    "acquisti", "approvvigionament", "suprimentos", "inkoop", "inkoper", "zakup", "kupiec", "закуп", "баер", "байер",
    "購買", "バイヤー", "仕入", "調達", "구매", "바이어", "소싱", "수입",
)


def is_decision_title(text: str) -> bool:
    text = unicodedata.normalize("NFKC", text).lower()
    return any(word in text for word in _WORDS)


# 韩文、带重音的字有两种写法，两边统一成一种再比
_WORDS = tuple(unicodedata.normalize("NFKC", word) for word in DECISION_WORDS)


def prompt_lines(country: str) -> list[str]:
    """这个国家的人把采购岗位叫什么；没有整理过的语言不带。"""
    lines = [f"- {search_terms.LANGUAGES[language][0]}: {', '.join(LOCAL_TITLES[language])}"
             for language in search_terms.COUNTRY_LANGUAGES.get(country, []) if language in LOCAL_TITLES]
    return ["Job titles used in this country, search with them as well as the English ones:", *lines] if lines else []
