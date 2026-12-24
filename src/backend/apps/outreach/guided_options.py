"""指令搜索（M8）的固定内容：搜索方向、规模、客户痛点、四套现成指令，资料包「客户开发」里的当地买家词和公司后缀。

- 四套指令只是初始值，存在搜索设置里，管理员可以改。
- 这里不放起订量、交期这类公司事实，它们从知识库取（guided.conditions）。
- 不引用 models（models 要用 default_presets 当默认值）。
"""
from dataclasses import dataclass

# 名录类网站：找名单时要能看，但不当成客户入库（入库时照样按排除名单挡掉）
DIRECTORY_SITES = {"europages.com", "wlw.de", "wer-liefert-was.de", "kompass.com"}


@dataclass(frozen=True)
class Direction:
    code: str
    label: str
    text: str
    words: tuple[str, ...] = ()  # 带哪几类当地词（PACK_TERMS 的键）
    suffixes: bool = False  # 带当地公司后缀


DIRECTIONS = [
    Direction("WAREHOUSE", "仓库型批发商", """SEARCH DIRECTION: wholesalers with their own warehouse or distribution centre.
Look for trade suppliers in industrial and logistics areas that keep stock of this product range. Go through the main commercial cities one after another; combine the product with local words for warehouse, distribution centre, wholesale store, cash and carry.
found_on_zh: say what shows that they hold stock or run a warehouse.""", ("wholesaler", "wholesale", "warehouse")),
    Direction("IMPORT", "进口批发商", """SEARCH DIRECTION: importers, wholesalers and distributors.
Look for companies that describe themselves as importer, wholesaler or distributor of this product range. Adapt searches like: "<product>" importer OR distributor OR wholesaler <country>; <local product word> <local word for wholesaler>; <product> with local company forms; pages on the country's own domain.
Open the company's website and check that it sells to trade customers (dealer area, wholesale, B2B), not only to consumers.
found_on_zh: say what shows that they sell to the trade.""", ("importer", "distributor", "wholesaler", "wholesale"), True),
    Direction("DIRECTORY", "名录和展商", """SEARCH DIRECTION: exhibitor lists, association member lists and trade directories.
First find lists: exhibitor lists of trade fairs for outdoor, camping, caravan, garden and leisure furniture; member lists of trade associations and buying groups; trade directories; PDF lists. Pick suitable companies from them, then open each company's own website.
Return the company, never the directory, the fair or the association itself. Skip companies that make furniture in their own factory: many exhibitors are manufacturers that compete with us.
found_on_zh: name the list and the year."""),
    Direction("CHAIN", "连锁门店", """SEARCH DIRECTION: retail chains and specialist stores that buy centrally.
Look for regional and national chains (several own stores) in camping and caravan accessories, garden centres, DIY, sporting goods, discount and furniture, and for showrooms and buying groups. The head office must be in this country and buy for all stores.
found_on_zh: say how many stores they have and where you saw it.""", ("retailer", "store")),
    Direction("BRAND_LIST", "品牌榜单", """SEARCH DIRECTION: brands named in rankings.
First find rankings, product tests, buying guides and best-seller lists for this product in this country (test magazines, trade press, marketplace best sellers). Collect the brands they name, then find the company that owns each brand and open its official website.
Only return a brand whose owning company is based in this country. Do not make your own ranking.
found_on_zh: name the list, its year and the position if it gives one."""),
]
DIRECTION_BY_CODE = {item.code: item for item in DIRECTIONS}

# 规模：(中文, 给 AI 的英文)；只按人数，年销售额大多查不到
SIZES = {
    "ANY": ("不限", ""),
    "SMALL": ("10～50 人", "about 10-50 employees"),
    "MEDIUM": ("50～250 人", "about 50-250 employees"),
    "LARGE": ("250 人以上", "more than 250 employees"),
}

# 客户痛点：(中文, 给 AI 的英文, 下拉里的分组)。来自知识库「目标客户类型」的采购触发和主要顾虑
PAINS = {
    "SEASON_SHORT": ("旺季交付不足", "supply runs short in the spring/summer season", "进口批发商"),
    "SUPPLIER_UNSTABLE": ("供应商涨价或质量不稳", "the current supplier raises prices or has unstable quality", "进口批发商"),
    "ADD_OUTDOOR": ("想加户外品类", "they are adding outdoor / camping categories to their range", "进口批发商"),
    "BACKUP_CHINA": ("找中国备份供应商", "they want a second source in China", "进口批发商"),
    "SPRING_BUYING": ("春夏季节采购", "they buy seasonal outdoor goods for spring and summer promotions", "连锁零售"),
    "PRIVATE_LABEL": ("做自有品牌", "they are building a private label", "连锁零售"),
    "SWITCH_SUPPLIER": ("想换供应商", "they want to change supplier", "连锁零售"),
    "NEW_CATEGORY": ("新品类上市", "they are launching a new product category", "连锁零售"),
    "BAD_REVIEWS": ("差评集中、评分下降", "their products get repeated complaints or falling ratings", "电商卖家"),
    "RETURNS": ("退货多", "they have many returns", "电商卖家"),
    "NEW_BEFORE_SEASON": ("旺季前找新品", "they look for new models before the season", "电商卖家"),
    "NEW_SERIES": ("出新系列", "they are launching a new series", "户外品牌"),
    "FIND_ODM": ("找 ODM", "they look for an ODM partner", "户外品牌"),
    "UPGRADE": ("产品结构升级", "they want to improve the structure of an existing model", "户外品牌"),
}


def default_presets() -> list[dict]:
    """四套现成指令的初始值（知识库「目标客户类型」「产品与买家匹配」整理，待客户确认）。"""
    return [
        {"id": "importer", "name": "进口批发商", "buyer_types": ["importer", "wholesale distributor"],
         "products": ["folding camping chair", "camping cot", "blow molded folding table"], "size": "ANY",
         "pains": ["SEASON_SHORT", "SUPPLIER_UNSTABLE", "ADD_OUTDOOR", "BACKUP_CHINA"], "directions": ["WAREHOUSE", "IMPORT"]},
        {"id": "chain", "name": "连锁零售",
         "buyer_types": ["retail chain", "supermarket chain", "garden centre", "outdoor specialty retailer"],
         "products": ["camping cot", "blow molded folding table", "garden swing", "garden umbrella", "gazebo"], "size": "ANY",
         "pains": ["SPRING_BUYING", "PRIVATE_LABEL", "SWITCH_SUPPLIER", "NEW_CATEGORY"], "directions": ["CHAIN"]},
        {"id": "online", "name": "电商卖家", "buyer_types": ["online retailer", "e-commerce brand", "Amazon seller"],
         "products": ["padded camping chair", "quick-fold camping chair", "camping cot"], "size": "ANY",
         "pains": ["BAD_REVIEWS", "RETURNS", "NEW_BEFORE_SEASON"], "directions": ["BRAND_LIST"]},
        {"id": "brand", "name": "户外品牌", "buyer_types": ["outdoor brand", "camping brand", "private label brand"],
         "products": ["padded camping chair", "quick-fold camping chair", "camping cot"], "size": "ANY",
         "pains": ["NEW_SERIES", "FIND_ODM", "UPGRADE"], "directions": ["BRAND_LIST", "DIRECTORY"]},
    ]


# 13 种语言的买家词（资料包 references/local-keywords.md）。只给指令搜索用，不写进公用词表
PACK_TERMS = {
    "de": {"wholesaler": ["Großhändler"], "distributor": ["Vertriebspartner", "Distributor"], "importer": ["Importeur"], "retailer": ["Einzelhändler"], "warehouse": ["Lager", "Warenlager"], "store": ["Geschäft", "Laden"], "wholesale": ["Großhandel"]},
    "fr": {"wholesaler": ["Grossiste"], "distributor": ["Distributeur"], "importer": ["Importateur"], "retailer": ["Détaillant"], "warehouse": ["Entrepôt"], "store": ["Magasin"], "wholesale": ["Vente en gros"]},
    "es": {"wholesaler": ["Mayorista"], "distributor": ["Distribuidor"], "importer": ["Importador"], "retailer": ["Minorista"], "warehouse": ["Almacén"], "store": ["Tienda"], "wholesale": ["Venta al por mayor"]},
    "it": {"wholesaler": ["Grossista"], "distributor": ["Distributore"], "importer": ["Importatore"], "retailer": ["Rivenditore", "Dettagliante"], "warehouse": ["Magazzino"], "store": ["Negozio"], "wholesale": ["Ingrosso", "Vendita all'ingrosso"]},
    "ja": {"wholesaler": ["卸売業者", "問屋"], "distributor": ["販売代理店", "ディストリビューター"], "importer": ["輸入業者", "インポーター"], "retailer": ["小売業者"], "warehouse": ["倉庫"], "wholesale": ["卸売"]},
    "ko": {"wholesaler": ["도매상", "도매업체"], "distributor": ["유통업체", "딜러"], "importer": ["수입업체", "수입상"], "retailer": ["소매상"], "warehouse": ["창고"], "wholesale": ["도매"]},
    "pt": {"wholesaler": ["Atacadista"], "distributor": ["Distribuidor"], "importer": ["Importador"], "retailer": ["Varejista"], "warehouse": ["Armazém", "Depósito"], "store": ["Loja"], "wholesale": ["Atacado"]},
    "nl": {"wholesaler": ["Groothandel", "Groothandelaar"], "distributor": ["Distributeur"], "importer": ["Importeur"], "retailer": ["Detailhandelaar"], "store": ["Winkel"], "wholesale": ["Groothandel"]},
    "pl": {"wholesaler": ["Hurtownik"], "distributor": ["Dystrybutor"], "importer": ["Importer"], "retailer": ["Sprzedawca detaliczny"], "warehouse": ["Magazyn"], "wholesale": ["Hurt"]},
    "ru": {"wholesaler": ["Оптовик", "Оптовый продавец"], "distributor": ["Дистрибьютор"], "importer": ["Импортер"], "retailer": ["Розничный продавец"], "warehouse": ["Склад"], "store": ["Магазин"], "wholesale": ["Оптовая торговля"]},
    "tr": {"wholesaler": ["Toptancı"], "distributor": ["Distribütör"], "importer": ["İthalatçı"], "retailer": ["Perakendeci"], "store": ["Mağaza"], "wholesale": ["Toptan"]},
    "vi": {"wholesaler": ["Nhà bán buôn", "Bán sỉ"], "distributor": ["Nhà phân phối"], "importer": ["Nhà nhập khẩu"], "retailer": ["Nhà bán lẻ"]},
    "th": {"wholesaler": ["ผู้ค้าส่ง", "ขายส่ง"], "distributor": ["ผู้จัดจำหน่าย"], "importer": ["ผู้นำเข้า"], "retailer": ["ผู้ค้าปลีก"]},
}
PACK_ALIASES = {"wholesale distributor": "wholesaler"}  # 我们的买家类型 → 资料包里的词

# 当地公司后缀（资料包 references/business-suffixes.md）
COMPANY_SUFFIXES = {
    "DE": "GmbH, GmbH & Co. KG, AG, KG, OHG", "AT": "GmbH", "CH": "GmbH, AG", "FR": "SARL, SAS, SA", "IT": "S.r.l., S.p.A.",
    "ES": "S.L., S.A.", "NL": "B.V., N.V.", "BE": "BV, SRL, NV, SA", "SE": "AB", "DK": "ApS, A/S", "FI": "Oy", "NO": "AS",
    "PL": "Sp. z o.o., S.A.", "CZ": "s.r.o.", "PT": "Lda", "HU": "Kft.", "GB": "Ltd, PLC, LLP", "US": "Inc., LLC, Corp., Co.",
    "CA": "Inc., Ltd., Corp.", "BR": "Ltda., S.A.", "MX": "S.A. de C.V.", "AU": "Pty Ltd", "JP": "株式会社, 有限会社",
    "KR": "주식회사", "IN": "Pvt. Ltd.", "SG": "Pte Ltd", "MY": "Sdn Bhd", "TR": "A.Ş., Ltd. Şti.", "RU": "ООО, АО",
    "ZA": "Pty Ltd", "AE": "LLC, FZE, FZC",
}
