"""合同里的图片统一缩小、转成 JPG 或 PNG 再放进去，坏图当没有。"""
from io import BytesIO

from PIL import Image, ImageChops


def shrink(path, longest=1000):
    if not path:
        return None
    try:
        with Image.open(path) as source:
            source.seek(0)
            image = source.convert("RGBA" if "A" in source.getbands() or "transparency" in source.info else "RGB")
            image.thumbnail((longest, longest))
            output = BytesIO()
            image.save(output, "PNG" if image.mode == "RGBA" else "JPEG", quality=85)
    except Exception:  # noqa: BLE001 坏图的报错种类很多，任何一种都不该让合同出不来
        return None
    output.seek(0)
    return output, image.width, image.height


def stamp(path):
    """公章去掉白底，只留红色，盖在字上不会把字挡掉。"""
    try:
        with Image.open(path) as source:
            image = source.convert("RGBA")
    except Exception:  # noqa: BLE001 同上
        return None
    image.thumbnail((900, 900))
    red, green, blue, alpha = image.split()
    # 红得越明显越不透明；白底、灰影的三个颜色差不多，就成了透明
    strength = ImageChops.subtract(red, ImageChops.lighter(green, blue)).point(lambda value: min(255, max(0, value - 12) * 5))
    alpha = ImageChops.multiply(strength, alpha)
    image.putalpha(alpha)
    # 裁掉四周空白，这样每家的章印出来一样大
    if edge := alpha.point(lambda value: 255 if value > 90 else 0).getbbox():
        image = image.crop(edge)
    output = BytesIO()
    image.save(output, "PNG")
    output.seek(0)
    return output


def fit(width, height, max_width, max_height):
    scale = min(max_width / width, max_height / height, 1)
    return width * scale, height * scale
