from decimal import Decimal

from rest_framework.exceptions import ValidationError


def validate_lesson_result(lesson, answers, training):
    """Validate the values used by subsequent lessons. The two interfaces have different form steps."""
    assembly = training["workshop"] == "ASSEMBLY"

    def check(key, valid):
        if not valid:
            raise ValidationError({"answers": f"练习步骤 {key} 的结果不完整或与练习单不符。"})

    def quantity(key, positive=False):
        value = answers.get(key)
        check(key, type(value) is int and value >= (1 if positive else 0))
        return value

    def names(key):
        values = answers.get(key)
        check(key, isinstance(values, list) and bool(values) and all(isinstance(s, str) and s.strip() for s in values))
        return values

    if lesson in {"wage", "cutting-wage"}:
        price = answers.get("price")
        check("price", type(price) in (int, float) and price > 0)
        if lesson == "cutting-wage":
            parts = {p["name"] for p in training["cuttingParts"]}
            check("pieces", set(names("pieces")) <= parts)
    elif lesson == "issue":
        labels = names("material")
        check("material", len(labels) == 1)
        qty = quantity("issueQuantity", positive=True)
        choices = [r for r in training["materialRows"] if " · ".join(filter(None, [r["name"], r["specification"]])) == labels[0]]
        available = training["warehouseStock"]
        check("issueQuantity", any(qty <= sum(Decimal(b["quantity"]) for b in available if b["key"] == row["key"]
              and b["unit"] == row["unit"] and b["quality"] == "AVAILABLE") for row in choices))
    elif lesson == "assign":
        operation = answers.get("operations")
        ops = [operation] if isinstance(operation, str) else names("operations")
        check("operations", set(ops) <= set(training["operations"]))
        if assembly:
            check("employees", set(names("employees")) == {"练习员工甲", "练习员工乙"})
        else:
            check("person", answers.get("person") in ("练习员工甲", "练习员工乙"))
    elif lesson in {"report", "employee"}:
        quantity("quantityA" if lesson == "report" else "employeeQuantity")
        if assembly:
            quantity("quantityB")
            if lesson == "report":
                for index in range(len(training["operations"]) - 1):
                    quantity(f"otherQuantity{index}")
    elif lesson == "review":
        check("taskNumber", answers.get("taskNumber") == training["taskNumber"])
    else:
        quantity("quantity", positive=True)
        if lesson == "cutting-receipt":
            quantity("cuttingSets", positive=True)
