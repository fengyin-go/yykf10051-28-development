"""费用台账领域服务：分路段核销授权、交班批次结算与支出调整。

- 核销只能由持有该施工段有效授权单的经办人办理，金额不得越过授权余额；
  超出边界的支出直接返回失败，不能部分或全部标成已核销。
- 核销结果按方案落到养护方案结算台账，并保留授权单号与原核销凭据。
- 同一笔付款后续的支出调整只能由实际留下继续办理责任的人签署；
  已交班的人旧待办不可重复调整，原核销凭据仍可回查。
"""
from __future__ import annotations

from typing import Any

from app.services import expense_rules as rules
from app.services.base import BaseModuleService
from app.store import store


class BudgetService(BaseModuleService):
    MODULE = "budget"
    ENTITY = "费用台账"
    OPERATION_TERM = "台账确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "台账编号", "费用类别", "发生金额", "关联方案", "施工段",
        "责任经办人", "核销状态", "授权单号", "附注",
    ]
    REQUIRED_FIELDS = ["台账编号", "费用类别", "发生金额"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"台账确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    DOMAIN_ACTIONS = {
        "发起核销", "提交核销", "核销签发", "支出调整", "交班签收", "交班拒绝",
    }

    def execute_domain_action(self, entry_id, action, context):
        if action not in self.DOMAIN_ACTIONS:
            return False, (None, "")
        if action in ("交班签收", "交班拒绝"):
            return True, self._handle_handover(entry_id, action, context)
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return True, (None, f"{self.ENTITY} {entry_id} 不存在或已归档")
        handler = {
            "发起核销": self._submit_writeoff,
            "提交核销": self._submit_writeoff,
            "核销签发": self._sign_writeoff,
            "支出调整": self._adjust_writeoff,
        }[action]
        return True, handler(entry, action, context)

    # ------------------------------------------------------------------ 核销
    def _resolve(self, entry, context):
        """核对岗位可办范围与授权范围单，返回 (授权, 操作人, 施工段, 金额)。"""
        operator = rules.text(rules.pick(context, "operator"))
        position = rules.text(rules.pick(context, "position"))
        amount = rules.pick(context, "amount")
        amount = rules.amount_of(entry) if amount is None else rules.number_value(amount)
        if amount is None:
            return None, "发生金额不是有效数字，无法核销"
        if not operator:
            return None, "缺少经办人，无法核对岗位可办范围"

        section = rules.section_of(entry) or rules.text(rules.pick(context, "section"))
        if not section:
            return None, "缺少施工段，无法核对分路段核销权限"

        scope_error = rules.check_position_scope(operator, position, section)
        if scope_error:
            return None, scope_error

        plan = rules.plan_of(entry)
        auth = rules.find_authorization(
            number=rules.text(rules.pick(context, "authorization")),
            operator=operator,
            section=section,
            plan=plan,
        )
        auth_error = rules.validate_authorization(
            auth, operator=operator, section=section, plan=plan, amount=amount)
        if auth_error:
            return None, auth_error
        return (auth, operator, section, amount), None

    def _submit_writeoff(self, entry, action, context):
        if entry.get("核销状态") == rules.WRITTEN:
            return None, "该笔支出已完成核销，不能重复签发"
        operator = rules.text(rules.pick(context, "operator"))
        queued_to = rules.text(entry.get("核销经办人"))
        if (entry.get("核销状态") == rules.PENDING and queued_to
                and queued_to != operator
                and entry.get("交班状态") != "已签收"):
            return None, (
                f"该笔核销已在 {queued_to} 的签发队列中，"
                f"{operator} 未经交班签收不能接手"
            )
        resolved, error = self._resolve(entry, context)
        if error:
            return None, error
        auth, operator, section, amount = resolved
        if amount != rules.amount_of(entry):
            return None, "核销金额必须等于台账发生金额，不能只核销一部分"

        entry["施工段"] = section
        entry["支出归属"] = section
        entry["实际经办人"] = operator
        entry["核销经办人"] = operator
        entry["授权单号"] = rules.text(auth.get("授权单号"))
        entry["授权余额"] = rules.remaining_amount(auth)
        entry["pending"] = True
        entry["核销状态"] = rules.PENDING
        return entry, (
            f"{section} {amount:g} 元已进入 {operator} 的核销签发队列，"
            f"授权单 {auth.get('授权单号')}"
        )

    def _sign_writeoff(self, entry, action, context):
        if entry.get("核销状态") == rules.WRITTEN:
            return None, "该笔支出已完成核销，只能针对后续差额发起支出调整"
        queued_to = rules.text(entry.get("核销经办人"))
        operator = rules.text(rules.pick(context, "operator"))
        if queued_to and operator and queued_to != operator:
            return None, (
                f"该笔核销已在 {queued_to} 的签发队列中，"
                f"{operator} 未经交班签收不能签发"
            )
        resolved, error = self._resolve(entry, context)
        if error:
            return None, error
        auth, operator, section, amount = resolved
        queued_auth = rules.text(entry.get("授权单号"))
        if queued_auth and queued_auth != rules.text(auth.get("授权单号")):
            return None, "当前授权单与队列中的核销凭据不一致，不能签发"
        if rules.amount_of(entry) != amount:
            return None, "签发金额与台账发生金额不一致，不能只核销一部分"
        return self._apply_writeoff(entry, auth, operator, section, amount, context)

    def _apply_writeoff(self, entry, auth, operator, section, amount, context):
        # 授权余额按实际核销金额扣减；跨方案合并仍挂在原授权单上。
        auth["已核销金额"] = float(auth.get("已核销金额", 0) or 0) + amount
        receipt = rules.receipt_number(entry, "核销")
        entry["核销状态"] = rules.WRITTEN
        entry["核销经办人"] = operator
        entry["核销凭据"] = receipt
        entry["授权余额"] = rules.remaining_amount(auth)
        entry["pending"] = False
        entry["abnormal"] = False
        entry["status"] = "已确认"

        settlement = rules.append_settlement(
            plan=rules.plan_of(entry),
            ledger=rules.text(entry.get("台账编号")),
            section=section,
            kind="施工段核销",
            amount=amount,
            signer=operator,
            auth_number=rules.text(auth.get("授权单号")),
            receipt=receipt,
            note=rules.text(context.get("remark")),
            source_plan=rules.text(auth.get("关联方案")),
        )
        entry["结算编号"] = settlement["结算编号"]
        return entry, (
            f"{entry['台账编号']} 已完成 {section} {amount:g} 元核销，"
            f"签字人 {operator}，凭据 {receipt}，结算 {settlement['结算编号']}"
        )

    # ------------------------------------------------------------------ 调整
    def _adjust_writeoff(self, entry, action, context):
        if entry.get("核销状态") != rules.WRITTEN:
            return None, "该笔支出尚未完成核销，不能发起支出调整"
        operator = rules.text(rules.pick(context, "operator"))
        if not operator:
            return None, "缺少经办人，无法核对支出调整责任"
        delta = rules.number_value(rules.pick(context, "amount"))
        if delta is None:
            return None, "支出调整金额不是有效数字"
        if delta < 0:
            return None, "补还金额不能为负"

        current_handler = rules.handler_of(entry)
        if current_handler != operator:
            return None, (
                f"该笔支出当前的实际经办人是 {current_handler}，"
                f"{operator} 不可用旧待办重复调整"
            )
        if entry.get("调整完成"):
            return None, "该笔支出的调整已经办结，旧待办不可重复使用"

        auth_number = rules.text(entry.get("授权单号"))
        auth = rules.find_authorization(
            number=auth_number, operator=operator,
            section=rules.section_of(entry), plan=rules.plan_of(entry))
        if auth is None:
            return None, f"原授权单「{auth_number}」已不可回查，不能签署支出调整"
        if rules.text(auth.get("经办人")) != operator:
            # 原核销凭据仍挂在原授权单上；调整人使用自己对该施工段的独立授权。
            auth = rules.find_authorization(
                number=None, operator=operator,
                section=rules.section_of(entry), plan=rules.plan_of(entry))
            if auth is None or rules.state_of(auth) != rules.AUTH_ACTIVE:
                return None, (
                    f"当前续办人 {operator} 对施工段「{rules.section_of(entry)}」"
                    "没有独立有效授权，不能签署支出调整"
                )
        if rules.state_of(auth) != rules.AUTH_ACTIVE:
            return None, f"授权单「{auth.get('授权单号')}」状态为{rules.state_of(auth)}，不能签署支出调整"

        remaining = rules.remaining_amount(auth)
        if delta > remaining + 1e-9:
            return None, (
                f"补还 {delta:g} 元超过授权余额 {remaining:g} 元，"
                "不能标记为已核销"
            )

        # 原核销凭据保留；调整另开回执并落到同一方案结算台账。
        receipt = rules.receipt_number(entry, "调整")
        auth["已调整金额"] = float(auth.get("已调整金额", 0) or 0) + delta
        entry["调整状态"] = "已调整"
        entry["调整金额"] = delta
        entry["调整经办人"] = operator
        entry["调整凭据"] = receipt
        entry["调整授权单号"] = rules.text(auth.get("授权单号"))
        entry["调整完成"] = True
        entry["授权余额"] = rules.remaining_amount(auth)
        entry["pending"] = False

        settlement = rules.append_settlement(
            plan=rules.plan_of(entry),
            ledger=rules.text(entry.get("台账编号")),
            section=rules.section_of(entry),
            kind="支出调整",
            amount=delta,
            signer=operator,
            auth_number=auth_number,
            receipt=receipt,
            note=rules.text(context.get("remark")),
            source_plan=rules.text(auth.get("关联方案")),
        )
        entry["调整结算编号"] = settlement["结算编号"]
        return entry, (
            f"支出调整 {delta:g} 元已由 {operator} 签署，凭据 {receipt}，"
            f"原核销凭据 {entry.get('核销凭据')} 仍可回查"
        )

    # ------------------------------------------------------------------ 交班
    def _handle_handover(self, entry_id, action, context):
        """交班批次结算：批次挂在台账记录上，接收人按独立授权签收。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        batch_number = rules.text(rules.pick(context, "batch"))
        receiver = rules.text(rules.pick(context, "operator")) or rules.text(
            rules.pick(context, "receiver"))
        batch = next(
            (row for row in store.rows("handover")
             if rules.text(row.get("批次编号")) == batch_number
             and int(row.get("挂接台账", 0)) == int(entry_id)),
            None,
        )
        if batch is None:
            return None, f"没有找到挂在台账 {entry_id} 上的交班批次「{batch_number}」"
        if batch.get("状态") == "已签收":
            return None, "该交班批次已签收，不能重复确认"
        if not receiver:
            return None, "缺少接收人，无法完成交班"

        if action == "交班拒绝":
            batch["状态"] = "已拒绝"
            batch["接收人"] = receiver
            batch["pending"] = False
            return entry, f"交班批次「{batch_number}」已由 {receiver} 拒绝，责任仍留在交出人"

        sections = [
            rules.text(item) for item in batch.get("施工段列表", []) if rules.text(item)]
        receiver_auths: dict[str, dict[str, Any]] = {}
        for section in sections:
            auth = rules.find_authorization(
                number=None, operator=receiver, section=section,
                plan=rules.plan_of(entry))
            if auth is None or rules.state_of(auth) != rules.AUTH_ACTIVE:
                return None, (
                    f"{receiver} 对施工段「{section}」没有独立有效授权，不能签收该批次"
                )
            receiver_auths[section] = auth

        batch["状态"] = "已签收"
        batch["接收人"] = receiver
        batch["pending"] = False
        batch["签收凭据"] = f"交班-{batch_number}-{receiver}"

        teller = rules.text(batch.get("交出人"))
        for row in store.rows("budget"):
            if int(row.get("id", 0)) not in {int(item) for item in batch.get("台账列表", [])}:
                continue
            row["责任经办人"] = receiver
            row["实际经办人"] = receiver
            row["交班批次"] = batch_number
            if row.get("核销状态") == rules.PENDING and rules.text(
                    row.get("核销经办人")) == teller:
                # 队列里的签发权随批次交接，但必须使用接收人对该施工段的独立授权。
                row["核销经办人"] = receiver
                auth = receiver_auths.get(rules.section_of(row))
                if auth is not None:
                    row["授权单号"] = rules.text(auth.get("授权单号"))
        entry["交班状态"] = "已签收"
        entry["交班批次"] = batch_number
        return entry, (
            f"交班批次「{batch_number}」已由 {receiver} 按独立授权签收，"
            f"续办责任移交 {receiver}"
        )

    # ------------------------------------------------------------------ 回查
    def trace(self, entry):
        auth_number = rules.text(entry.get("授权单号"))
        auth = next(
            (row for row in store.rows("authscope")
             if rules.text(row.get("授权单号")) == auth_number), None)
        receipts = [
            row for row in store.rows("settlement")
            if rules.text(row.get("台账编号")) == rules.text(entry.get("台账编号"))
        ]
        handover = [
            row for row in store.rows("handover")
            if int(row.get("挂接台账", 0)) == int(entry.get("id", 0))
            or int(entry.get("id", 0)) in {int(i) for i in row.get("台账列表", [])}
        ]
        return {
            "台账": entry,
            "授权范围": auth,
            "支出归属": entry.get("支出归属") or rules.section_of(entry),
            "实际经办人": entry.get("实际经办人") or rules.handler_of(entry),
            "核销凭据": entry.get("核销凭据"),
            "调整凭据": entry.get("调整凭据"),
            "结算台账": receipts,
            "交班记录": handover,
        }

    def after_create(self, entry, context=None):
        context = context or {}
        section = rules.text(rules.pick(context, "section"))
        handler = rules.text(rules.pick(context, "operator")) or rules.text(
            rules.pick(context, "handler"))
        if section:
            entry["施工段"] = section
            entry["支出归属"] = section
        if handler:
            entry["责任经办人"] = handler
            entry["实际经办人"] = handler
        if entry.get("负责人"):
            entry.setdefault("责任经办人", rules.text(entry.get("负责人")))
        entry.setdefault("核销状态", rules.UNWRITTEN)
