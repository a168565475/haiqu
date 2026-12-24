"""产品卡和海报（M10）：规格和照片按型号绑在一起；海报用真实照片、固定版式。"""
import io

from django.test import SimpleTestCase
from PIL import Image

from apps.outreach import posters, product_cards

from .super_kb import SuperKB

TEXTS = {"kicker": "For the Demo range", "headline": ["Seat fabric", "tearing?"], "sub": "Folding armchair with a double-layer 600D polyester seat",
         "big": "500 pcs", "big_note": "to start, per item", "facts": ["Lead time about 45 days", "ISO 9001:2015"], "company": "Hitree Leisure Products"}


class ProductCardTests(SuperKB, SimpleTestCase):
    def test_spec_and_photos_belong_to_the_same_model(self):
        self.use_kb()
        cards = product_cards.load()
        self.assertEqual(list(cards), ["XY-118A", "XY-118D", "XY-605A"])  # 有照片的型号各一张卡，没照片的系列一张
        chair = cards["XY-118D"]
        self.assertEqual((chair.series, chair.name_zh, chair.name_en), ("XY-118", "夹棉扶手露营椅", "Reinforced Padded Camping Chair"))
        self.assertEqual([p.id for p in chair.photos], ["xy-118d-main", "xy-118d-cup"])
        text = "\n".join(chair.features)
        for expected in ("钢管 Ø19×1 mm", "padded sponge", "62×62×102", "约 4.0 kg", "每箱 4 件，外箱 103×28×28 cm", "扶手网兜杯托", "承重按订单配置"):
            self.assertIn(expected, text)
        for hidden in ("Ø16", "第 116 行", "÷", "–", "认证", "180"):
            self.assertNotIn(hidden, text)
        self.assertEqual(cards["XY-605A"].photos, ())
        self.assertEqual((chair.outsourced, cards["XY-605A"].outsourced), (False, True))

    def test_unreviewed_pages_are_not_used(self):
        self.use_kb(status="草稿")
        self.assertEqual(product_cards.load(), {})

    def test_facts_come_from_the_reviewed_page(self):
        self.use_kb()
        facts = {"moq": "500", "moq_large": "200–300", "days": "45", "iso": "ISO 9001:2015"}
        self.assertEqual(posters.our_facts(), facts)
        self.assertEqual(posters.our_facts("铝板折叠桌")["moq"], "200–300")  # 大件另有起订量
        self.use_kb(status="草稿")
        self.assertEqual(posters.our_facts(), {})


class PosterTests(SuperKB, SimpleTestCase):
    def setUp(self):
        self.root = self.use_kb()
        self.photo = product_cards.load()["XY-118D"].photos[0]

    def test_wide_and_tall_pictures(self):
        wide = Image.open(io.BytesIO(posters.render(TEXTS, self.photo.path)))
        self.assertEqual((wide.format, wide.size), ("JPEG", (2000, 800)))
        self.assertGreater(wide.getpixel((1500, 350))[2], wide.getpixel((1500, 350))[0] + 60)  # 右边看得到蓝色的产品
        self.assertLess(max(wide.getpixel((1000, 780))), 60)  # 底部深色条
        tall = Image.open(io.BytesIO(posters.render(TEXTS, self.photo.path, tall=True)))
        self.assertEqual(tall.size, (1284, 2778))
        self.assertLess(len(posters.render(TEXTS, self.photo.path)), 500_000)

    def test_long_foreign_text_still_fits(self):
        long = {**TEXTS, "headline": ["Sitzbezug reißt schon", "nach kurzer Zeit ein?"], "big": "Ihre Farben, Ihr Logo", "big_note": "ab 500 Stück pro Artikel",
                "sub": "Klappsessel mit doppellagigem 600D-Polyester an Sitz und Rücken, Schaumstoff dazwischen und eingefassten Kanten"}
        self.assertEqual(Image.open(io.BytesIO(posters.render(long, self.photo.path))).size, (2000, 800))

    def test_text_limits(self):
        self.assertEqual(posters.problems(TEXTS), [])
        self.assertIn("标题", posters.problems({**TEXTS, "headline": ["A very long headline that cannot fit", "x"]})[0])
        self.assertIn("价格", posters.problems({**TEXTS, "sub": "Lowest price folding chair"})[0])
