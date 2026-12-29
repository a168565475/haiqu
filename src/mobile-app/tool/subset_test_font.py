"""截图比对用的中文字体：从安卓系统自带的 NotoSansCJK 里只留用到的字。

用法（模拟器开着时先把系统字体拉下来）：
    adb pull /system/fonts/NotoSansCJK-Regular.ttc <目录>
    adb pull /system/fonts/Roboto-Regular.ttf <目录>
    python3 tool/subset_test_font.py <目录>

截图里出现方块，就是有新字没收进来，重跑一次。
"""

import pathlib
import struct
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SUBSET = 'bin/cache/artifacts/engine/darwin-x64/font-subset'
SIMPLIFIED = 2  # 字体包里第 3 个是简体


def single_face(collection: bytes, index: int) -> bytes:
    """从 .ttc 里取出一个字体。"""
    offset = struct.unpack_from('>I', collection, 12 + 4 * index)[0]
    version, count = struct.unpack_from('>4sH', collection, offset)
    header = collection[offset:offset + 12]
    records, body = b'', b''
    start = 12 + 16 * count
    for i in range(count):
        tag, checksum, at, length = struct.unpack_from(
            '>4sIII', collection, offset + 12 + 16 * i)
        records += struct.pack('>4sIII', tag, checksum, start + len(body), length)
        body += collection[at:at + length]
        body += b'\0' * (-len(body) % 4)
    return header + records + body


def used_characters() -> set[int]:
    sources = [*ROOT.glob('lib/**/*.dart'), *ROOT.glob('test/**/*.dart'),
               ROOT / '../../docs/designs/mobile_app_202612/screens.html']
    text = ''.join(path.read_text('utf-8') for path in sources if path.exists())
    return {ord(char) for char in text if ord(char) > 127}


def subset(flutter: pathlib.Path, source: pathlib.Path, target: pathlib.Path,
           characters: set[int]) -> None:
    codepoints = ' '.join(f'optional:{char}' for char in sorted(characters))
    subprocess.run([flutter / SUBSET, target, source],
                   input=codepoints + '\n', text=True, check=True)
    print(target.relative_to(ROOT), target.stat().st_size)


def main() -> None:
    fonts = pathlib.Path(sys.argv[1])
    flutter = pathlib.Path(
        subprocess.check_output(['which', 'flutter'], text=True).strip()
    ).resolve().parent.parent
    ascii_characters = set(range(32, 127))
    with tempfile.TemporaryDirectory() as folder:
        face = pathlib.Path(folder) / 'NotoSansSC.otf'
        face.write_bytes(single_face(
            (fonts / 'NotoSansCJK-Regular.ttc').read_bytes(), SIMPLIFIED))
        subset(flutter, face, ROOT / 'test/fonts/NotoSansSC-subset.otf',
               used_characters() | ascii_characters)
    subset(flutter, fonts / 'Roboto-Regular.ttf',
           ROOT / 'test/fonts/Roboto-subset.ttf',
           ascii_characters | {0x2022, 0xB7})


if __name__ == '__main__':
    main()
