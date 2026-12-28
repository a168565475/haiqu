"""超级开发信测试用的小知识库：两个产品系列页、照片清单、对外事实页。"""
import shutil
import tempfile
from pathlib import Path

from django.test import override_settings
from PIL import Image, ImageDraw

HEAD = '---\ntitle: "{title}"\n分类: {category}\nstatus: {status}\n访问级别: 内部\n更新日期: "2026-12-22"\n---\n'
CHAIR = """# XY-118 夹棉扶手露营椅

| 项目 | 内容 |
| --- | --- |
| 系列 | XY-118（Padded Folding Camping Armchairs） |
| 生产 | 嗨趣武义工厂（折叠椅、折叠床为自产核心品类） |

## 规格参数

| 型号 | 名称 | 框架 | 座面 | 展开尺寸（cm） | 折叠尺寸（cm） | 单件重量 | 收纳袋 | 原表位置 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| XY-118A | Padded Folding Camping Chair | 钢管 Ø16×0.8 mm | Double-layer 600D polyester, PE coated | 62×62×102 | – | 约 3.0 kg（箱净重÷每箱件数） | 210D carry bag | [[raw/表|规格摘录]] 第 115 行 |
| XY-118D | Reinforced Padded Camping Chair | 钢管 Ø19×1 mm | Double-layer 600D polyester, PVC coated, padded sponge | 62×62×102 | – | 约 4.0 kg（箱净重÷每箱件数） | 210D carry bag | [[raw/表|规格摘录]] 第 116 行 |

## 包装与装柜

| 型号 | 外箱（cm） | 每箱件数 | 毛重/净重（kg/箱） |
| --- | --- | --- | --- |
| XY-118D | 103×28×28 | 4 | 17/16 |

## 承重

客户说明承重按买家要求配置（调整管壁和配件），没有固定数据；常见范围 100–180 kg。

## 检测

不要说本系列已认证。
"""
TABLE = """# XY-605 铝板折叠桌

| 项目 | 内容 |
| --- | --- |
| 生产 | 外采：合作工厂生产，不称自产（客户 2026-12-22 确认） |

## 规格参数

| 型号 | 名称 | 框架 | 座面 | 展开尺寸（cm） |
| --- | --- | --- | --- | --- |
| XY-605A | Aluminium Folding Table | 铝管 | Aluminium | 70×70×70 |
"""
FACTS = """# 对外事实使用规则

| 事项 | 对外说法 |
| --- | --- |
| 公司名称 | 一律用 Zhejiang Hitree Leisure Products Co., Ltd.（浙江嗨趣） |
| MOQ | 每款 500 个；桌子、套装等大件 200–300 个 |
| 交期 | 约 45 天 |
| 认证 | ISO 9001:2015（有效期至 2029-11）；amfori BSCI 审核 |
"""
PHOTOS = """- 文件: xy-118a-main.jpg
  型号: &a
  - XY-118A
  说明: 展开，正面
- 文件: xy-118d-main.jpg
  型号: &d
  - XY-118D
  说明: 展开，正面
- 文件: xy-118d-cup.jpg
  型号: *d
  说明: 扶手网兜杯托
"""


def photo(path: Path) -> None:
    image = Image.new("RGB", (800, 600), (232, 233, 236))
    ImageDraw.Draw(image).rectangle((250, 80, 550, 540), fill=(60, 130, 190))
    image.save(path, quality=90)


class SuperKB:
    """给 TestCase 混入：self.use_kb() 之后知识库换成这个小的。"""

    def add_page(self, root, title, body, status="已审核"):
        (root / "wiki" / f"{title}.md").write_text(HEAD.format(title=title, category="销售与客户", status=status) + body, encoding="utf-8")

    def use_kb(self, status="已审核"):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        series, rules, photos = root / "wiki/产品/型号系列", root / "wiki/流程与制度", root / "attachments/产品照片"
        for folder in (series, rules, photos):
            folder.mkdir(parents=True)
        for path, title, category, body in [(series / "XY-118 夹棉扶手露营椅.md", "XY-118 夹棉扶手露营椅", "产品", CHAIR),
                                            (series / "XY-605 铝板折叠桌.md", "XY-605 铝板折叠桌", "产品", TABLE),
                                            (rules / "对外事实使用规则.md", "对外事实使用规则", "流程与制度", FACTS)]:
            path.write_text(HEAD.format(title=title, category=category, status=status) + body, encoding="utf-8")
        (photos / "照片清单.yaml").write_text(PHOTOS, encoding="utf-8")
        for name in ("xy-118a-main", "xy-118d-main", "xy-118d-cup"):
            photo(photos / f"{name}.jpg")
        override = override_settings(OUTREACH_KB_PROVIDER="obsidian", OUTREACH_KB_DIR=str(root), OUTREACH_KB_INCLUDE_DRAFTS=False)
        override.enable()
        self.addCleanup(override.disable)
        return root
