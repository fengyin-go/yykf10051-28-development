"""费用核销共享规则：分路段授权、经办责任、回执与结算台账。

规则集中在这里，费用台账、交班批次、养护方案和结算台账都调用同一套判定，
避免一个模块放行、另一个模块拒绝。
"""
from __future__ import annotations

from typing import Any

from app.store import store

# 核销状态
UNWRITTEN = "未核销"
PENDING = "待签发"
WRITTEN = "已核销"

# 授权状态
AUTH_ACTIVE = "有效"
AUTH_REVOKED = "已撤销"
AUTH_EXPIRED = "已失效"

# 上下文别名：窗口、脚本和外部调用可能用中文键，统一收口。
CONTEXT_KEYS = {
    "operator": (
        "operator", "经办人", "操作人", "receiver", "接收人", "签收人",
        "责任经办人", "实际经办人",
    ),
    "position": ("position", "岗位"),
    "section": ("section", "施工段", "路段", "费用归属段"),
    "amount": ("amount", "金额", "发生金额", "调整金额"),
    "authorization": ("authorization", "授权单号"),
    "batch": ("batch", "批次编号", "交班批次"),
    "receiver": ("receiver", "接收人", "签收人"),
    "from_operator": ("from_operator", "交出人"),
    "target_plan": ("target_plan", "合并后方案编号", "新方案编号"),
    "target_entry": ("target_entry",),
    "entries": ("entries", "台账列表"),
    "source_plans": ("source_plans", "原方案列表", "合并前方案"),
    "sections": ("sections", "施工段列表"),
}


def pick(context: dict[str, Any] | None, key: str) -> Any:
    for name in CONTEXT_KEYS.get(key, (key,)):
        if context and context.get(name) not in (None, ""):
            return context.get(name)
    return None


def text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def number_value(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(text(value).replace("元", "").replace(",", ""))
    except ValueError:
        return None


def amount_of(entry: dict[str, Any]) -> float:
    return number_value(entry.get("发生金额")) or 0.0


def section_of(entry: dict[str, Any]) -> str:
    return text(entry.get("施工段") or entry.get("路段") or entry.get("费用归属段"))


def handler_of(entry: dict[str, Any]) -> str:
    return text(
        entry.get("责任经办人")
        or entry.get("经办人")
        or entry.get("实际经办人")
        or entry.get("负责人")
    )


def plan_of(entry: dict[str, Any]) -> str:
    return text(entry.get("关联方案") or entry.get("方案编号"))


def state_of(row: dict[str, Any]) -> str:
    """授权/批次等附属记录统一读状态：标准字段 status，兼容中文「状态」。"""
    return text(row.get("status") or row.get("状态"))


def auth_rows() -> list[dict[str, Any]]:
    return store.rows("authscope")


def plan_is_linked(auth: dict[str, Any], plan: str) -> bool:
    if not plan:
        return True
    if text(auth.get("关联方案")) == plan:
        return True
    linked = auth.get("关联方案列表") or []
    return plan in {text(item) for item in linked}


def find_authorization(
    *,
    number: str | None,
    operator: str,
    section: str,
    plan: str,
) -> dict[str, Any] | None:
    """按授权单号，或按 经办人+施工段（+方案链路）找到合法授权。"""
    rows = auth_rows()
    if number:
        return next(
            (row for row in rows if text(row.get("授权单号")) == text(number)), None)
    candidates = [
        row for row in rows
        if text(row.get("经办人")) == operator
        and text(row.get("施工段")) == section
        and state_of(row) == AUTH_ACTIVE
    ]
    if plan:
        linked = [row for row in candidates if plan_is_linked(row, plan)]
        candidates = linked or candidates
    if len(candidates) <= 1:
        return candidates[0] if candidates else None
    with_room = [row for row in candidates if remaining_amount(row) > 0]
    return (with_room or candidates)[-1]


def remaining_amount(auth: dict[str, Any]) -> float:
    limit = number_value(auth.get("授权金额")) or 0.0
    used = number_value(auth.get("已核销金额")) or 0.0
    adjusted = number_value(auth.get("已调整金额")) or 0.0
    return limit - used - adjusted


def position_row(operator: str, position: str) -> dict[str, Any] | None:
    rows = [row for row in store.rows("position") if state_of(row) == "有效"]
    for row in rows:
        if operator and text(row.get("操作人")) == operator:
            return row
    for row in rows:
        if position and text(row.get("岗位")) == position:
            return row
    return None


def check_position_scope(operator: str, position: str, section: str) -> str | None:
    """岗位可办范围核对：财务只核销领到手的施工段支出。"""
    row = position_row(operator, position)
    if row is None:
        return None
    allowed = [
        item.strip() for item in text(row.get("可办施工段")).replace("、", ",").split(",")
        if item.strip()
    ]
    if section and allowed and section not in allowed:
        return (
            f"操作人「{operator}」（岗位 {row.get('岗位')}）可办范围"
            f"「{row.get('可办施工段')}」不含施工段「{section}」"
        )
    return None


def validate_authorization(
    auth: dict[str, Any] | None,
    *,
    operator: str,
    section: str,
    plan: str,
    amount: float,
) -> str | None:
    """费用授权范围单：核对支出归属、实际经办人与余额边界。"""
    if auth is None:
        return f"没有找到 {operator} 对施工段「{section}」的有效费用授权，不能核销"
    if state_of(auth) != AUTH_ACTIVE:
        return f"授权单「{auth.get('授权单号')}」状态为{state_of(auth)}，不能继续办理"
    if text(auth.get("经办人")) != operator:
        return (
            f"授权单「{auth.get('授权单号')}」的经办人是 "
            f"{auth.get('经办人')}，与当前操作人 {operator} 不一致"
        )
    if text(auth.get("施工段")) != section:
        return (
            f"授权单「{auth.get('授权单号')}」范围是施工段「{auth.get('施工段')}」，"
            f"不能用于「{section}」支出"
        )
    if plan and not plan_is_linked(auth, plan):
        return (
            f"授权单对应方案「{auth.get('关联方案')}」，与支出归属方案「{plan}」不一致"
        )
    if amount > remaining_amount(auth) + 1e-9:
        return (
            f"支出 {amount:g} 元超过授权余额 {remaining_amount(auth):g} 元，"
            "不能部分或全部标记为已核销"
        )
    return None


def receipt_number(entry: dict[str, Any], kind: str = "核销") -> str:
    ledger = text(entry.get("台账编号")) or str(entry.get("id"))
    return f"{kind}-{ledger}-{entry.get('id')}"


def append_settlement(
    *,
    plan: str,
    ledger: str,
    section: str,
    kind: str,
    amount: float,
    signer: str,
    auth_number: str,
    receipt: str,
    note: str = "",
    source_plan: str = "",
) -> dict[str, Any]:
    """把施工段核销/调整结果落到养护方案结算台账。"""
    rows = store.rows("settlement")
    entry = {
        "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
        "status": "已确认",
        "pending": False,
        "abnormal": False,
        "结算编号": f"STL-{len(rows) + 1:04d}",
        "关联方案": plan,
        "台账编号": ledger,
        "施工段": section,
        "凭据类型": kind,
        "发生金额": amount,
        "签字人": signer,
        "授权单号": auth_number,
        "核销凭据": receipt,
        "原方案": source_plan,
        "附注": note,
    }
    rows.append(entry)
    return entry
