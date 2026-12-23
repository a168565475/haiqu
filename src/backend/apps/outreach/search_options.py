"""搜索用的品类、买家类型：英文（搜索和保存用）+ 中文（下拉里一起显示）。

来源：客户的两本目录册（产品目录与型号系列）、统一知识库 P0 核心词、业务员 Jason 的核心词分级、
目标客户类型和重点市场页。搜索设置里存英文；不在这里的词也可以自己输入。
"""

# （英文, 中文, 分组）
PRODUCTS = [
    # 客户先定的 10 个
    ("camping chair", "露营椅", "椅子"),
    ("beach chair", "沙滩椅", "椅子"),
    ("folding chair", "折叠椅", "椅子"),
    ("camping bed", "露营床", "床"),
    ("folding bed", "折叠床", "床"),
    ("folding table", "折叠桌", "桌子"),
    ("tent", "帐篷", "帐篷与遮阳"),
    ("gazebo", "凉棚", "帐篷与遮阳"),
    ("garden umbrella", "花园遮阳伞", "帐篷与遮阳"),
    ("folding wagon", "折叠拖车", "拖车与收纳"),
    # 椅子
    ("folding camping chair", "折叠露营椅", "椅子"),
    ("padded camping chair", "夹棉折叠椅", "椅子"),
    ("quick-fold camping chair", "一键聚拢椅", "椅子"),
    ("director chair", "导演椅", "椅子"),
    ("moon chair", "月亮椅", "椅子"),
    ("fishing chair", "钓鱼椅", "椅子"),
    ("fishing stool", "钓鱼凳", "椅子"),
    ("folding stool", "折叠凳", "椅子"),
    ("zero gravity chair", "零重力椅", "椅子"),
    ("recliner chair", "躺椅", "椅子"),
    ("rocking chair", "摇椅", "椅子"),
    ("kids chair", "儿童椅", "椅子"),
    ("stadium seat", "体育场座椅", "椅子"),
    ("butterfly chair", "蝴蝶椅", "椅子"),
    ("aluminium chair", "铝椅", "椅子"),
    ("floor chair", "地板椅", "椅子"),
    ("picnic chair", "野餐椅", "椅子"),
    # 床
    ("camping cot", "行军床", "床"),
    ("beach lounger", "沙滩躺床", "床"),
    ("sun lounger", "日光躺床", "床"),
    # 桌子
    ("camping table", "露营桌", "桌子"),
    ("picnic table", "野餐桌", "桌子"),
    ("blow molded folding table", "吹塑折叠桌", "桌子"),
    ("aluminium table", "铝桌", "桌子"),
    ("camping kitchen table", "露营厨房桌", "桌子"),
    ("table and chair set", "桌椅套装", "桌子"),
    # 帐篷与遮阳
    ("camping tent", "露营帐篷", "帐篷与遮阳"),
    ("beach tent", "沙滩帐篷", "帐篷与遮阳"),
    ("pop up tent", "速开帐篷", "帐篷与遮阳"),
    ("roof top tent", "车顶帐篷", "帐篷与遮阳"),
    ("kids play tent", "儿童帐篷", "帐篷与遮阳"),
    ("pop up canopy", "折叠遮阳棚", "帐篷与遮阳"),
    ("patio umbrella", "庭院伞", "帐篷与遮阳"),
    ("beach umbrella", "沙滩伞", "帐篷与遮阳"),
    # 庭院
    ("outdoor furniture", "户外家具", "庭院"),
    ("camping furniture", "露营家具", "庭院"),
    ("patio furniture set", "庭院桌椅套装", "庭院"),
    ("rattan furniture", "藤编家具", "庭院"),
    ("garden swing", "花园秋千", "庭院"),
    ("hanging egg chair", "吊篮椅", "庭院"),
    ("hammock", "吊床", "庭院"),
    ("hammock stand", "吊床架", "庭院"),
    ("trampoline", "蹦床", "庭院"),
    # 拖车与收纳
    ("shopping trolley", "购物拉车", "拖车与收纳"),
    ("hand truck", "手推车", "拖车与收纳"),
    ("shopping basket", "购物篮", "拖车与收纳"),
    ("picnic basket", "野餐篮", "拖车与收纳"),
    ("folding basket", "折叠篮", "拖车与收纳"),
    ("laundry basket", "洗衣篮", "拖车与收纳"),
    ("collapsible bucket", "折叠水桶", "拖车与收纳"),
    ("cooler bag", "冷藏包", "拖车与收纳"),
    ("storage box", "收纳箱", "拖车与收纳"),
    ("sleeping bag", "睡袋", "拖车与收纳"),
    ("beach mat", "沙滩垫", "拖车与收纳"),
]

BUYER_TYPES = [
    # 搜索设置里原有的 6 个
    ("importer", "进口商", "进口与批发"),
    ("wholesale distributor", "批发分销商", "进口与批发"),
    ("outdoor brand", "户外品牌", "品牌"),
    ("camping store", "露营用品店", "零售"),
    ("garden centre", "园艺中心", "零售"),
    ("online retailer", "网店", "电商"),
    # 进口与批发
    ("distributor", "分销商", "进口与批发"),
    ("wholesaler", "批发商", "进口与批发"),
    ("regional distributor", "区域分销商", "进口与批发"),
    ("sourcing office", "采购办事处", "进口与批发"),
    ("buying office", "买手办公室", "进口与批发"),
    ("seasonal buyer", "季节性采购商", "进口与批发"),
    # 零售
    ("retail chain", "连锁零售商", "零售"),
    ("supermarket chain", "连锁商超", "零售"),
    ("department store", "百货公司", "零售"),
    ("DIY home improvement store", "建材家居连锁", "零售"),
    ("furniture retailer", "家具零售商", "零售"),
    ("outdoor specialty retailer", "户外专业零售商", "零售"),
    ("sporting goods retailer", "体育用品零售商", "零售"),
    ("discount store", "折扣店", "零售"),
    # 品牌
    ("camping brand", "露营品牌", "品牌"),
    ("private label brand", "自有品牌买家", "品牌"),
    ("garden furniture brand", "庭院家具品牌", "品牌"),
    ("DTC brand", "直销品牌", "品牌"),
    # 电商
    ("Amazon seller", "亚马逊卖家", "电商"),
    ("e-commerce brand", "电商品牌", "电商"),
    ("marketplace seller", "电商平台卖家", "电商"),
    # 项目
    ("event rental company", "活动租赁公司", "项目"),
    ("hospitality supplier", "酒店用品供应商", "项目"),
    ("promotional products company", "礼品促销公司", "项目"),
]

PRODUCT_NAMES = {english.lower(): chinese for english, chinese, _ in PRODUCTS}
BUYER_TYPE_NAMES = {english.lower(): chinese for english, chinese, _ in BUYER_TYPES}


def options(table) -> list[dict]:
    return [{"value": english, "zh": chinese, "group": group} for english, chinese, group in table]
