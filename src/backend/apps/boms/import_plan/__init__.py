"""按单生成 BOM 导入预览，使用只读任务和目录资料核对计划。"""
from .service import build_import_plan

__all__ = ["build_import_plan"]
