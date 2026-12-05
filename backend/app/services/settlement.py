"""养护方案结算台账：施工段核销与支出调整结果的落账凭据。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class SettlementService(BaseModuleService):
    MODULE = "settlement"
    ENTITY = "结算台账"
    OPERATION_TERM = "结算确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "结算编号", "关联方案", "台账编号", "施工段", "凭据类型",
        "发生金额", "签字人", "授权单号", "核销凭据",
    ]
    REQUIRED_FIELDS = ["结算编号", "关联方案", "台账编号"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"结算确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
