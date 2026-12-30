"""外协能在手机上给车缝单登记发料：裁床的裁片直接发给车缝厂（用户 2026-12-30 定）。

做法和 grant_pickup_role 一样，只换一条权限；从仓库发、带辅料的不放行。
"""
from apps.access_control.module_operations import DISPATCH_CUT_PIECES

from .grant_pickup_role import Command as GrantCommand


class Command(GrantCommand):
    help = "给外协岗位加上“车缝外发 · 裁床发料”，范围是整个模块；默认只看不改。"
    permission = DISPATCH_CUT_PIECES
