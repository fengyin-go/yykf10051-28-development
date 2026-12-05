"""养护方案领域服务：方案合并与授权边界核对。

南北两段合并到同一方案号时，合并审批只改变"支出归属的方案"，
不改变每笔支出原有的施工段授权：甲仍只能核销北段，乙仍按自己的独立授权接南段。
"""
from __future__ import annotations

from app.services import expense_rules as rules
from app.services.base import BaseModuleService
from app.store import store


class RepairService(BaseModuleService):
    MODULE = "repair"
    ENTITY = "养护方案"
    OPERATION_TERM = "方案确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["方案编号", "病害类型", "处置措施", "预估造价", "负责人", "附注"]
    REQUIRED_FIELDS = ["方案编号", "病害类型", "处置措施"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"方案确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    DOMAIN_ACTIONS = {"方案合并", "方案合并审批"}

    def execute_domain_action(self, entry_id, action, context):
        if action not in self.DOMAIN_ACTIONS:
            return False, (None, "")
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return True, (None, f"{self.ENTITY} {entry_id} 不存在或已归档")
        return True, self._merge(entry, action, context)

    def _merge(self, entry, action, context):
        """K5 合并：把南、北两个方案并到 target_plan，同时登记合并审批。"""
        approver = rules.text(rules.pick(context, "operator"))
        if not approver:
            return None, "缺少合并审批人，不能合并方案"
        target_plan = rules.text(rules.pick(context, "target_plan"))
        if not target_plan:
            return None, "缺少合并后的方案编号，不能合并"

        sources = [
            rules.text(item) for item in rules.pick(context, "source_plans") or []
            if rules.text(item)
        ]
        if not sources:
            sources = [rules.text(entry.get("方案编号"))]
        sections = [
            rules.text(item) for item in rules.pick(context, "sections") or []
            if rules.text(item)
        ]
        if not sections:
            sections = [rules.text(entry.get("病害类型"))]

        # 合并只改归属方案号；每笔支出的施工段授权仍挂在原授权单上。
        pending = [
            row for row in store.rows("budget")
            if rules.text(row.get("关联方案")) in sources
            and row.get("核销状态") == rules.PENDING
        ]
        approved = action == "方案合并审批"
        merge = self._record_merge(
            entry, target_plan, sources, sections, approver, approved)
        merge["待签发核销"] = [rules.text(row.get("台账编号")) for row in pending]

        entry["合并方案"] = target_plan
        entry["原方案"] = sources[0] if sources else entry.get("方案编号")
        if approved:
            entry["status"] = "已确认"
            entry["状态"] = "已确认"
            entry["pending"] = False
        else:
            entry["status"] = "待确认"
            entry["状态"] = "待确认"
            entry["pending"] = True

        if not approved:
            return entry, (
                f"已提交方案合并：{'、'.join(sources)} → {target_plan}，等待合并审批；"
                "合并本身不扩大任何经办人的施工段授权"
            )
        conflict = (
            f"；合并审批与 {len(pending)} 笔待签发核销并存，"
            "这些核销仍按原授权单签发，不因新方案编号转移签发权"
            if pending else ""
        )
        return entry, (
            f"合并审批通过：{'、'.join(sources)} → {target_plan}，"
            f"各施工段授权边界不变，合并凭据 {merge['合并凭据']}{conflict}"
        )

    def _record_merge(self, entry, target_plan, sources, sections, approver, approved):
        rows = store.rows("merger")
        receipt = f"合并-{sources[0] if sources else entry.get('方案编号')}-{target_plan}"
        merge = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            "status": "已确认" if approved else "待确认",
            "pending": not approved,
            "abnormal": False,
            "合并单号": f"MERGE-{len(rows) + 1:04d}",
            "原方案": sources[0] if sources else rules.text(entry.get("方案编号")),
            "原方案列表": sources,
            "合并后方案": target_plan,
            "施工段列表": sections,
            "审批人": approver,
            "合并凭据": receipt,
            "授权边界": "按施工段与原授权单保持不变",
        }
        rows.append(merge)

        # 原授权单登记合并后方案号，仅用于结算回查，不作为跨段授权依据。
        for auth in store.rows("authscope"):
            if rules.text(auth.get("关联方案")) in sources:
                linked = list(auth.get("关联方案列表") or [])
                if target_plan not in linked:
                    linked.append(target_plan)
                auth["关联方案列表"] = linked

        if approved:
            # 审批通过后支出归属改为同一方案号，但施工段和原授权单原样保留。
            for ledger in store.rows("budget"):
                if rules.text(ledger.get("关联方案")) in sources:
                    ledger["原方案"] = rules.text(ledger.get("关联方案"))
                    ledger["关联方案"] = target_plan
            for plan in store.rows("repair"):
                if rules.text(plan.get("方案编号")) in sources:
                    plan["合并方案"] = target_plan
        return merge

    def trace(self, entry):
        source_plan = rules.text(entry.get("方案编号"))
        merged_plan = rules.text(entry.get("合并方案"))
        relevant = {
            source_plan, merged_plan,
            rules.text(entry.get("原方案")),
        } - {""}
        ledgers = [
            row for row in store.rows("settlement")
            if rules.text(row.get("关联方案")) in relevant
        ]
        auths = [
            row for row in store.rows("authscope")
            if rules.text(row.get("关联方案")) in relevant
            or merged_plan in {rules.text(item) for item in row.get("关联方案列表", [])}
        ]
        merges = [
            row for row in store.rows("merger")
            if rules.text(row.get("原方案")) in relevant
            or rules.text(row.get("合并后方案")) in relevant
        ]
        return {
            "养护方案": entry,
            "结算台账": ledgers,
            "授权范围": auths,
            "合并记录": merges,
        }
