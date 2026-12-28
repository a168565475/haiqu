"""认得的名字。判断他是不是叫它现在办之前先去掉：人名、厂名、产品和料的名字里带着“不、会、连、总”，会被当成别的意思。

国家名、获客的品类名不用查库，在 ``asking_now`` 里直接去掉；客户名在话里已经换成代号。
"""
import re

from django.core.cache import cache

KEEP = 600
# 名字里从这些字起头的一小截（不锈钢、靠背、总成）就够用：他很少把料名说全
_FROM = re.compile("(?=([没不还肯终竟居又才只怎难是最真会很太越被靠比总凡得别几多少过了吗呢哪谁要停催派退][一-鿿]{1,3}))")  # 每个这样的字都各取一截，前后可以重叠
_NOT_A_NAME = re.compile("^(不要|不用|没有|不能|不是|还没|还是|是不|要不|过了|退回|停用|停产|催办)")


def known_names() -> frozenset[str]:
    return cache.get_or_set("assistant:known-names", _load, KEEP)


def _load() -> frozenset[str]:
    from apps.material_catalog.models import MaterialCatalog
    from apps.organizations.models import Employee
    from apps.outsourcing.models import OutsourcingFactory
    from apps.product_catalog.models import ProductCatalogName
    from apps.products.models import ProductInformation

    whole = {*Employee.objects.values_list("display_name", flat=True), *OutsourcingFactory.objects.values_list("name", flat=True)}
    things = {*ProductCatalogName.objects.values_list("name", flat=True), *MaterialCatalog.objects.values_list("name", flat=True).distinct(),
              *ProductInformation.objects.values_list("product_name", flat=True).distinct()}
    parts = {part[:length] for name in things for part in _FROM.findall(name) for length in range(2, len(part) + 1)}
    return frozenset({name.strip() for name in whole if len(name.strip()) >= 2} | {part for part in parts if not _NOT_A_NAME.match(part)})
