"""只给本机开发和测试用的极简 IMAP 服务器（只读）。不要在正式环境运行。

邮件按收件邮箱存成文件：<目录>/<邮箱>/<uid>.eml，文件修改时间当作收信时间；<目录>/<邮箱>/uidvalidity 可选。
支持收信程序用到的命令：CAPABILITY、LOGIN、SELECT/EXAMINE INBOX、UID SEARCH（ALL / UID a:b / SINCE 日期）、
UID FETCH（UID、INTERNALDATE、RFC822.SIZE、BODY.PEEK[] 和 BODY.PEEK[]<0.N>）、NOOP、LOGOUT。密码是 wrong 时登录失败（用来测「密码错误」）。

运行：python -m apps.mailer.devtools.imap_server --dir /imap-data --port 1143
"""
import argparse
import asyncio
import os
import re
import shlex
from datetime import datetime, timezone
from pathlib import Path

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def imap_date(moment: datetime) -> str:
    moment = moment.astimezone(timezone.utc)
    return f"{moment.day:02d}-{MONTHS[moment.month - 1]}-{moment.year} {moment:%H:%M:%S} +0000"


def mailbox_dir(root: Path, user: str) -> Path:
    safe = "".join(ch for ch in user.lower() if ch.isalnum() or ch in "@._-")
    return root / safe


def store(root: Path, user: str, raw: bytes, received: datetime | None = None) -> int:
    """放一封信进某个邮箱（测试脚本用），返回它的 uid。"""
    folder = mailbox_dir(Path(root), user)
    folder.mkdir(parents=True, exist_ok=True)
    uid = max([int(p.stem) for p in folder.glob("*.eml")] or [0]) + 1
    path = folder / f"{uid}.eml"
    path.write_bytes(raw)
    if received:
        stamp = received.timestamp()
        os.utime(path, (stamp, stamp))
    return uid


def _uid_set(spec: str, uids: list[int]) -> list[int]:
    chosen = set()
    top = max(uids) if uids else 0
    for part in spec.split(","):
        if ":" in part:
            low, high = part.split(":", 1)
            low_n = top if low == "*" else int(low)
            high_n = top if high == "*" else int(high)
            low_n, high_n = min(low_n, high_n), max(low_n, high_n)
            chosen.update(uid for uid in uids if low_n <= uid <= high_n)
            if high == "*" and uids and not any(low_n <= uid for uid in uids):
                chosen.add(top)  # 与真实服务器一致：「n:*」至少返回最后一封
        elif part == "*":
            if uids:
                chosen.add(top)
        else:
            if int(part) in uids:
                chosen.add(int(part))
    return sorted(chosen)


class Session:
    def __init__(self, root: Path, reader, writer):
        self.root, self.reader, self.writer = root, reader, writer
        self.user = ""
        self.messages: list[tuple[int, Path]] = []

    async def send(self, text: str | bytes):
        self.writer.write(text if isinstance(text, bytes) else text.encode())
        await self.writer.drain()

    def _load(self):
        folder = mailbox_dir(self.root, self.user)
        self.messages = sorted((int(p.stem), p) for p in folder.glob("*.eml")) if folder.exists() else []

    def _validity(self) -> str:
        path = mailbox_dir(self.root, self.user) / "uidvalidity"
        return path.read_text().strip() if path.exists() else "1"

    async def run(self):
        await self.send("* OK [CAPABILITY IMAP4rev1] dev IMAP ready\r\n")
        while True:
            line = await self.reader.readline()
            if not line:
                return
            text = line.decode("utf-8", "replace").rstrip("\r\n")
            if not text.strip():
                continue
            tag, _, rest = text.partition(" ")
            command, _, args = rest.partition(" ")
            if not await self.handle(tag, command.upper(), args):
                return

    async def handle(self, tag: str, command: str, args: str) -> bool:
        if command == "CAPABILITY":
            await self.send(f"* CAPABILITY IMAP4rev1\r\n{tag} OK CAPABILITY completed\r\n")
        elif command == "NOOP":
            await self.send(f"{tag} OK NOOP completed\r\n")
        elif command == "LOGOUT":
            await self.send(f"* BYE dev IMAP logging out\r\n{tag} OK LOGOUT completed\r\n")
            return False
        elif command == "LOGIN":
            parts = shlex.split(args)
            if len(parts) != 2 or parts[1] == "wrong":
                await self.send(f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials\r\n")
            else:
                self.user = parts[0]
                await self.send(f"{tag} OK LOGIN completed\r\n")
        elif not self.user:
            await self.send(f"{tag} NO not logged in\r\n")
        elif command in ("SELECT", "EXAMINE"):
            self._load()
            top = self.messages[-1][0] if self.messages else 0
            mode = "READ-ONLY" if command == "EXAMINE" else "READ-WRITE"
            await self.send(f"* {len(self.messages)} EXISTS\r\n* 0 RECENT\r\n* FLAGS (\\Seen)\r\n"
                            f"* OK [UIDVALIDITY {self._validity()}] UIDs valid\r\n* OK [UIDNEXT {top + 1}] next\r\n"
                            f"{tag} OK [{mode}] {command} completed\r\n")
        elif command == "UID":
            sub, _, sub_args = args.partition(" ")
            await self.uid(tag, sub.upper(), sub_args)
        else:
            await self.send(f"{tag} BAD unsupported command {command}\r\n")
        return True

    async def uid(self, tag: str, sub: str, args: str):
        self._load()
        uids = [uid for uid, _ in self.messages]
        if sub == "SEARCH":
            tokens = args.split()
            found = uids
            if len(tokens) >= 2 and tokens[0].upper() == "UID":
                found = _uid_set(tokens[1], uids)
            elif len(tokens) >= 2 and tokens[0].upper() == "SINCE":
                since = datetime.strptime(tokens[1], "%d-%b-%Y").date()
                found = [uid for uid, path in self.messages
                         if datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).date() >= since]
            await self.send(f"* SEARCH {' '.join(map(str, found))}".rstrip() + f"\r\n{tag} OK SEARCH completed\r\n")
        elif sub == "FETCH":
            spec, _, items = args.partition(" ")
            partial = re.search(r"BODY\.PEEK\[\]<0\.(\d+)>", items)
            positions = {uid: index for index, (uid, _) in enumerate(self.messages, start=1)}
            paths = dict(self.messages)
            for uid in _uid_set(spec, uids):
                raw = paths[uid].read_bytes()
                if "BODY.PEEK" not in items:
                    await self.send(f"* {positions[uid]} FETCH (UID {uid} RFC822.SIZE {len(raw)})\r\n")
                    continue
                section = "BODY[]"
                if partial:
                    raw, section = raw[:int(partial[1])], "BODY[]<0>"
                when = imap_date(datetime.fromtimestamp(paths[uid].stat().st_mtime, timezone.utc))
                await self.send(f'* {positions[uid]} FETCH (UID {uid} INTERNALDATE "{when}" {section} {{{len(raw)}}}\r\n'.encode()
                                + raw + b")\r\n")
            await self.send(f"{tag} OK FETCH completed\r\n")
        else:
            await self.send(f"{tag} BAD unsupported UID {sub}\r\n")


async def serve(root: Path, host: str, port: int):
    async def on_client(reader, writer):
        try:
            await Session(root, reader, writer).run()
        finally:
            writer.close()

    server = await asyncio.start_server(on_client, host, port)
    async with server:
        await server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description="本机开发用的只读 IMAP 服务器")
    parser.add_argument("--dir", default="/imap-data")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=1143)
    options = parser.parse_args()
    Path(options.dir).mkdir(parents=True, exist_ok=True)
    print(f"dev IMAP listening on {options.host}:{options.port}, data in {options.dir}", flush=True)
    asyncio.run(serve(Path(options.dir), options.host, options.port))


if __name__ == "__main__":
    main()
