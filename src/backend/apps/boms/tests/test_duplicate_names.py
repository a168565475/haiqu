from unittest import TestCase

from ..mcp.duplicate_names import duplicate_key


class DuplicateNameTests(TestCase):
    def test_carton_number_and_cover_are_both_required(self):
        key = duplicate_key("12号全盖纸箱", "PACKAGING")
        for name in ("12号全盖", "１２号-全盖纸箱", "12号/全盖", "12全盖纸箱", "12号纸箱全盖", "12号全盖箱"):
            with self.subTest(name=name):
                self.assertEqual(duplicate_key(name, "PACKAGING"), key)
        for name in ("12全盖", "12号", "12号纸箱", "11号全盖", "12号半盖", "12号天地盖", "内箱/12号全盖",
                     "外箱/12号全盖", "电商12号全盖纸箱", "12号加硬全盖纸箱", "12号全盖纸箱/备用"):
            with self.subTest(name=name):
                self.assertNotEqual(duplicate_key(name, "PACKAGING"), key)
        self.assertNotEqual(duplicate_key("12号全盖", "PLASTIC"), duplicate_key("12号全盖纸箱", "PLASTIC"))

    def test_preserves_identity_and_limiting_words(self):
        for a, b in (("织带", "平纹织带"), ("半盖", "全盖"), ("圆管", "扁管"), ("铁垫片", "塑料垫片"),
                     ("防松螺帽", "放松螺帽"), ("螺母", "螺帽"), ("蓝白锌", "镀白锌"), ("M-12", "M12"),
                     ("Φ1.6", "Φ16"), ("Φ16", "16"), ("16/18", "1618"), ("10 12", "1012"),
                     ("上件", "下件"), ("魔术贴/毛刺", "魔术贴毛刺"), ("左脚", "右脚")):
            with self.subTest(a=a, b=b):
                self.assertNotEqual(duplicate_key(a, "HARDWARE"), duplicate_key(b, "HARDWARE"))
        self.assertNotEqual(duplicate_key("网布", "AUXILIARY"), duplicate_key("网布", "FABRIC"))

    def test_safe_spacing_and_diameter_symbols(self):
        for a, b in (("小带垫-自攻螺丝", "小带垫自攻螺丝"), ("Ф16圆管-全通塑件", "Φ16圆管全通塑件"),
                     ("魔术贴 毛面", "魔术贴-毛面")):
            self.assertEqual(duplicate_key(a, "PLASTIC"), duplicate_key(b, "PLASTIC"))
