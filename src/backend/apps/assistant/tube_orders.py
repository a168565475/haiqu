"""以前在对话里建喷塑外发单的卡。现在带他去页面上填，这里只留旧卡的几行字，翻旧对话时还看得见。"""


def tube_rows(before: dict, after: dict, parameters: dict) -> list[dict]:
    def row(name, text):
        return {"name": name, "before": "", "after": text}

    parts = [row("部位", f"{line['part_name']} {line['spray_color'] or ''}：{line['quantity']} 支".replace(" ：", "：")
                 + (f"（订单要 {line['needed']} 支）" if line["quantity"] != line["needed"] else "")) for line in after["lines"]]
    return [row("产品", after["product"]), *parts, row("加工厂", after["lines"][0]["factory"]), row("工艺", after["craft"]),
            row("计划发出", after["planned_dispatch_date"]), row("预计回货", after["expected_return_date"])]
