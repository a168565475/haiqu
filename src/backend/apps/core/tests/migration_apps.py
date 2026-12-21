from types import SimpleNamespace

from django.apps import apps


class RetiredModelApps:
    """旧数据迁移按当时的模型读取已发号码；已退役的模型在现行代码中不存在，按没有历史号码处理。"""

    def get_model(self, app_label, model_name):
        try:
            return apps.get_model(app_label, model_name)
        except LookupError:
            numbers = SimpleNamespace(iterator=lambda: iter(()))
            query = SimpleNamespace(filter=lambda **_lookup: SimpleNamespace(values_list=lambda *_a, **_k: numbers))
            return SimpleNamespace(objects=SimpleNamespace(using=lambda _alias: query))
