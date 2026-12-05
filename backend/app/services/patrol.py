"""日常巡查领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class PatrolService(BaseModuleService):
    def after_create(self, entry, context=None):
        an = entry.get("发现异常", "")
        if an and "裂缝" in an:
            from app.store import store
            cr = store.rows("crack")
            cid = max((int(r.get("id",0)) for r in cr), default=0) + 1
            cr.append({"id": cid, "裂缝编号": f"CR-{cid}", "裂缝类型": "巡查发现",
                "裂缝长度": "", "裂缝宽度": "", "负责人": entry.get("负责人",""),
                "附注": an, "status": "草稿", "pending": True, "abnormal": False})
    MODULE = "patrol"
    ENTITY = "巡查"
    OPERATION_TERM = "巡查确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["巡查编号", "巡查路线", "巡查日期", "发现异常", "负责人", "附注"]
    REQUIRED_FIELDS = ["巡查编号", "巡查路线", "巡查日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"巡查确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
