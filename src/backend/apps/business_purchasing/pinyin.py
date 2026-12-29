"""供应商和人名的拼音，打首字母就能找到：锐升 → rs、ruisheng。"""
from functools import lru_cache

from pypinyin import Style, lazy_pinyin


@lru_cache(maxsize=4096)
def search_pinyin(*names):
    """每个名字给出首字母和全拼，用空格隔开；英文数字原样留着。"""
    parts = []
    for name in names:
        text = "".join(str(name or "").split())
        if text:
            parts += ["".join(lazy_pinyin(text, style=Style.FIRST_LETTER)), "".join(lazy_pinyin(text))]
    return " ".join(dict.fromkeys(parts)).lower()
