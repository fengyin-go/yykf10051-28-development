"""交班批次：尚未支付时把一批台账的续办责任交给下一班，由接收人按独立授权签收。"""
from __future__ import annotations

from app.services import expense_rules as rules
from app.services.base import BaseModuleService
from app.store import store


class HandoverService(BaseModuleService):
    MODULE = "handover"
    ENTITY = "交班批次"
    OPERATION_TERM = "交班确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "批次编号", "交出人", "接收人", "施工段列表", "关联方案",
        "挂接台账", "台账列表", "状态",
    ]
    REQUIRED_FIELDS = ["批次编号", "交出人", "施工段列表"]
    STATUS_ORDER = ["草稿", "待签收", "已签收", "已拒绝"]
    ACTION_RULES = {"交班确认": "待签收", "提交确认": "待签收", "撤回记录": "已拒绝"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def after_create(self, entry, context=None):
        context = context or {}
        sections = entry.get("施工段列表")
        if isinstance(sections, str):
            entry["施工段列表"] = [item for item in sections.replace("、", ",").split(",") if item]
        ledger_ids = entry.get("台账列表") or []
        if isinstance(ledger_ids, str):
            ledger_ids = [item for item in ledger_ids.replace("、", ",").split(",") if item.strip()]
        entry["台账列表"] = [int(item) for item in ledger_ids if str(item).strip().isdigit()]
        entry["挂接台账"] = int(context.get("ledger") or entry.get("挂接台账") or 0)
        entry["status"] = "待签收"
        entry["状态"] = "待签收"
        entry["pending"] = True

    def trace(self, entry):
        batches = [
            row for row in store.rows("handover")
            if int(row.get("id", 0)) == int(entry.get("id", 0))
        ]
        return {"交班批次": entry, "批次记录": batches}
