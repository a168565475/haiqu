"""合同里标红、加大的字。存成 [[红大:文字]]、[[红:文字]]、[[大:文字]]，其余照常。"""
import re

MARK = re.compile(r"\[\[(红大|红|大):(.*?)\]\]", re.S)
# 旧合同里这一项的名称几乎都是红的
RED_LABELS = {"单个净重"}


def runs(text):
    """拆成 (文字, 红, 大)。写得不完整的记号当普通文字。"""
    text, found, end = str(text or ""), [], 0
    for match in MARK.finditer(text):
        found += [(text[end:match.start()], False, False), (match[2], "红" in match[1], "大" in match[1])]
        end = match.end()
    return [row for row in [*found, (text[end:], False, False)] if row[0]]


def mark(text, red, big):
    kind = ("红" if red else "") + ("大" if big else "")
    return f"[[{kind}:{text}]]" if kind and text else text


def plain(text):
    return "".join(row[0] for row in runs(text))


def replace(text, values):
    """把 {交期} 这些换成填的内容；填的内容里不会再带记号，免得把外面的记号截断。"""
    for name, value in values.items():
        text = text.replace(name, plain(value).replace("[[", "[").replace("]]", "]"))
    return text


def cut(text, pieces):
    """pieces 是去掉记号以后切好的几段（段与段之间可能少一个换行），把记号补回每一段。"""
    chars = [(char, red, big) for part, red, big in runs(text) for char in part]
    result, position = [], 0
    for index, piece in enumerate(pieces):
        rows = chars[position:position + len(piece)]
        position += len(piece)
        if index < len(pieces) - 1 and position < len(chars) and chars[position][0] == "\n":
            position += 1
        out, start = "", 0
        for end in range(1, len(rows) + 1):
            if end == len(rows) or rows[end][1:] != rows[start][1:]:
                out += mark("".join(row[0] for row in rows[start:end]), *rows[start][1:])
                start = end
        result.append(out)
    return result
