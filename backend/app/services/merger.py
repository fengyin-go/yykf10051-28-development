"""方案合并记录：登记 K5 南北合并的审批结果，供之后回查授权边界。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class MergerService(BaseModuleService):
    MODULE = "merger"
    ENTITY = "方案合并记录"
    OPERATION_TERM = "合并审批"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "合并单号", "原方案", "合并后方案", "施工段列表",
        "审批人", "合并凭据", "授权边界",
    ]
    REQUIRED_FIELDS = ["合并单号", "原方案", "合并后方案"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"合并审批": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
