"""模型不替我们卡格式时，自己按 JSON Schema 逐项核对。

只认获客用到的几种写法：type、properties、required、additionalProperties: false、enum、items。
"""
from typing import Any

TYPES = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool}


def schema_problems(schema: dict[str, Any], value: Any, at: str = "answer") -> list[str]:
    """哪里对不上，英文，直接交给模型改；都对就是空的。"""
    kind = schema.get("type")
    if kind in TYPES and (not isinstance(value, TYPES[kind]) or (isinstance(value, bool) and kind != "boolean")):
        return [f"{at} must be of type {kind}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{at} must be one of: {', '.join(map(str, schema['enum']))}"]
    if isinstance(value, dict):
        known = schema.get("properties", {})
        found = [f"{at}.{name} is missing" for name in schema.get("required", []) if name not in value]
        if schema.get("additionalProperties") is False:
            found += [f"{at}.{name} is not allowed" for name in value if name not in known]
        return found + [row for name, item in value.items() if name in known for row in schema_problems(known[name], item, f"{at}.{name}")]
    if isinstance(value, list) and "items" in schema:
        return [row for index, item in enumerate(value) for row in schema_problems(schema["items"], item, f"{at}[{index}]")]
    return []


def example(schema: dict[str, Any]) -> Any:
    """照着格式摆一个样子给模型看，值都是占位的。"""
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "object":
        return {name: example(item) for name, item in schema.get("properties", {}).items()}
    if kind == "array":
        return [example(schema.get("items", {}))]
    return {"integer": 1, "number": 1.0, "boolean": False}.get(kind, "...")
