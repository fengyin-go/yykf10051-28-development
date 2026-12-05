"""费用授权范围单：明确每笔支出归属的施工段、实际经办人与可核销余额。"""
from __future__ import annotations

from app.services import expense_rules as rules
from app.services.base import BaseModuleService


class AuthScopeService(BaseModuleService):
    MODULE = "authscope"
    ENTITY = "费用授权范围单"
    OPERATION_TERM = "授权核对"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "授权单号", "经办人", "施工段", "关联方案", "授权金额",
        "已核销金额", "已调整金额", "状态",
    ]
    REQUIRED_FIELDS = ["授权单号", "经办人", "施工段", "关联方案", "授权金额"]
    STATUS_ORDER = ["草稿", "待确认", "有效", "已撤回"]
    ACTION_RULES = {"授权核对": "有效", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def after_create(self, entry, context=None):
        context = context or {}
        entry["已核销金额"] = rules.number_value(context.get("used")) or 0
        entry["已调整金额"] = rules.number_value(context.get("adjusted")) or 0
        entry["关联方案列表"] = list(context.get("plans") or [entry.get("关联方案")])
        entry["余额"] = rules.remaining_amount(entry)

    def trace(self, entry):
        return {
            "授权范围单": entry,
            "剩余余额": rules.remaining_amount(entry),
            "支出归属": entry.get("施工段"),
            "实际经办人": entry.get("经办人"),
        }
