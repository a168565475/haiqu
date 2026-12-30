"""业务员不能看供应商是哪家：所有返回的内容出去以前，在这里统一遮掉。

不只是名字。盖章合同、发票、付款回单的图片上都印着供应商，旧合同的文件名里也写着。
"""
BLANK = {
    "supplier": None, "supplier_name": "", "supplier_full_name": "", "suppliers": [], "same_supplier": [],
    "payee": {"holder": "", "bank": "", "number": ""},
    "files": [], "signed": [], "receipts": [],
}


# 走到哪一步、每步几张，里面的 supplier、signed 是步骤名，不是供应商
STEPS = {"steps", "waiting"}


def without_supplier(data):
    if isinstance(data, dict):
        return {key: _shown(key, value) for key, value in data.items()}
    if isinstance(data, list | tuple):
        return [without_supplier(row) for row in data]
    return data


def _shown(key, value):
    if key in STEPS:
        return value
    if key == "imported_from":  # 旧合同的文件名里带着供应商；页面还要靠它认出是旧合同，留个说法
        return "旧合同" if value else ""
    return BLANK[key] if key in BLANK else without_supplier(value)
