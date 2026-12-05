"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class ActionPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    action: str
    remark: str | None = None
    # 结构化办理上下文：窗口里的动作接口既能只传动作名，也能带上经办人、
    # 施工段、金额、授权单号等，由领域服务做岗位可办范围核对。
    operator: str | None = None
    from_operator: str | None = None
    section: str | None = None
    amount: float | None = None
    authorization: str | None = None
    batch: str | None = None
    target_plan: str | None = None
    source_plans: list[str] | None = None
    sections: list[str] | None = None
    target_entry: int | None = None
    entries: list[int] | None = None
    payload: dict[str, Any] = Field(default_factory=dict)

    def as_context(self) -> dict[str, Any]:
        context = self.model_dump(exclude={"action", "remark"}, exclude_none=True)
        context.update(self.payload)
        return context
