"""Build the portable WorkBuddy skill from the maintained ERP client and contracts."""
from argparse import ArgumentParser
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent / "accio_import"
SKILL = "haiqu-erp-import"


def build(output):
    files = {name: (HERE / name).read_bytes() for name in ("SKILL.md", "workbook.md")}
    for name in ("task.md", "bom.md", "source.md", "bind-mac.command", "bind-windows.cmd", "scripts/erp.py"):
        data = (SHARED / name).read_bytes()
        if name == "scripts/erp.py":
            default = b'CLIENT_NAME = "Accio"'
            if data.count(default) != 1:
                raise ValueError("ERP client profile declaration changed")
            data = data.replace(default, b'CLIENT_NAME = "WorkBuddy"')
        elif name in ("source.md", "bom.md"):
            data = data.replace(b"Accio", b"WorkBuddy")
        files[name] = data
    with ZipFile(output, "w") as package:
        for name, data in files.items():
            info = ZipInfo(f"{SKILL}/{name}")
            info.create_system = 3
            mode = 0o100755 if name == "bind-mac.command" else 0o100644
            info.external_attr = mode << 16
            package.writestr(info, data, compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
