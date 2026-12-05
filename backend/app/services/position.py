"""岗位可办范围：把岗位能办理的施工段登记下来，供核销时核对。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class PositionService(BaseModuleService):
    MODULE = "position"
    ENTITY = "岗位可办范围"
    OPERATION_TERM = "范围核对"
    ACTION_HOLD = None
    LIST_FIELDS = ["岗位", "操作人", "可办施工段", "状态", "负责人", "附注"]
    REQUIRED_FIELDS = ["岗位", "操作人", "可办施工段"]
    STATUS_ORDER = ["草稿", "待确认", "有效", "已撤回"]
    ACTION_RULES = {"范围核对": "有效", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
