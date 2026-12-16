"""读取知识库中的条件树。缺键和显式空值分别处理，未能验证的条件不能产生通过。"""
import json
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MISSING = object()
ARITY = {"eq":2,"contains":2,"matches":2,"not_matches":2,"excludes_width_token":2,
         "present":1,"blank":1,"in":2,"qty_equivalent":2,"converted_values":3,
         "dimensions_equal":4,"max":1}
NUMBER = r"\d+(?:\.\d+)?"
DIMENSION = re.compile(rf"\s*({NUMBER})\s*[*×xX]\s*({NUMBER})\s*(cm|mm|厘米|毫米|m|米)?\s*", re.I)


def validate(expr):
    if not isinstance(expr,list) or not expr or not isinstance(expr[0],str):
        raise ValueError("规则条件必须是带操作符的数组")
    op,*args=expr
    if not (op=="all" and args or op in ARITY and len(args)==ARITY[op]):
        raise ValueError("操作符或参数数目无效："+op)
    for index,arg in enumerate(args):
        if op=="all" or isinstance(arg,list) and not (op=="in" and index==1):
            validate(arg)
    if op in {"matches","not_matches"}: re.compile(args[1])


def load_rules(path):
    rules = {}
    for rule in json.loads(path.read_text(encoding="utf-8")):
        if rule["id"] in rules:
            raise ValueError("规则编号重复")
        validate(rule["when"])
        validate(rule["require"])
        rules[rule["id"]] = rule
    if set(rules) != {f"R{i:02}" for i in range(1, 23)}:
        raise ValueError("规则清单应包含 R01 至 R22")
    return rules


def numeric(value):
    if isinstance(value,bool): return None
    try:
        n=Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return n if n.is_finite() else None


def unit(value):
    return {"厘米":"cm","毫米":"mm","米":"m"}.get(str(value).lower(),str(value or "").lower())


def eq(a,b):
    if isinstance(a,bool) or isinstance(b,bool):return type(a) is type(b) and a==b
    if isinstance(a,(int,float,Decimal)) or isinstance(b,(int,float,Decimal)):
        x,y=numeric(a),numeric(b)
        return x is not None and x==y
    return a==b


def evaluate(expr,ctx):
    if isinstance(expr,str) and expr.startswith("$"):
        value=ctx
        for part in expr[1:].split("."):
            if not isinstance(value,dict) or part not in value:return MISSING
            value=value[part]
        return value
    if not isinstance(expr,list):return expr
    op,*args=expr
    if op=="all":
        results=[evaluate(a,ctx) for a in args]
        if any(r is False for r in results):return False
        return MISSING if any(r is MISSING for r in results) else True
    a=evaluate(args[0],ctx)
    if op=="in":
        return MISSING if a is MISSING else a in args[1]
    rest=[evaluate(v,ctx) for v in args[1:]]
    if a is MISSING or any(v is MISSING for v in rest):return MISSING
    if op=="max":
        ns=[numeric(v) for v in a]
        return max(ns) if ns and None not in ns else MISSING
    if op=="present":return a is not None and a!=""
    if op=="blank":return a is None or isinstance(a,str) and not a.strip()
    b=rest[0]
    if op=="eq":return eq(a,b)
    if op=="qty_equivalent":
        if numeric(b) is None:return MISSING
        return numeric(a)==numeric(b)
    if op=="contains":return str(b) in str(a or "")
    if op in {"matches","not_matches"}:
        found=re.search(b,str(a or "")) is not None
        return found if op=="matches" else not found
    if op=="excludes_width_token":
        # Bare numbers in yarn dimensions can equal a width coincidentally.
        return all(str(token).replace(" ","").casefold() not in str(a or "").replace(" ","").casefold()
                   for token in (b or []) if token)
    if op=="converted_values":
        if not isinstance(a,dict) or not a or not isinstance(b,dict):return MISSING
        for key,n in a.items():
            if key not in b or numeric(b[key]) is None or numeric(n) is None:return MISSING
            shown=numeric(b[key]); precision=Decimal(1).scaleb(min(shown.as_tuple().exponent,0))
            if (numeric(n)*numeric(rest[1])).quantize(precision,rounding=ROUND_HALF_UP)!=shown:return False
        return True
    if op=="dimensions_equal":
        match=DIMENSION.fullmatch(str(a or ""))
        if not match:return False
        return (numeric(match[1])==numeric(b) and numeric(match[2])==numeric(rest[1])
                and (not rest[2] or unit(match[3])==unit(rest[2])))
    raise ValueError("未知操作符 "+op)


def verdict(rule,ctx):
    when=evaluate(rule["when"],ctx)
    if when is False: return "不适用"
    if ctx.get("_unknown") or when is MISSING:return "资料不足"
    required=evaluate(rule["require"],ctx)
    if required is MISSING:return "资料不足"
    return "通过" if required else "违规"
