"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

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
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class GateOpenPayload(BaseModel):
    """灌溉工作台：持本田灌溉核验单确认实际开闸。"""

    ticket_code: str
    field_id: int | None = None
    field_code: str | None = None
    operator: str | None = None
    volume: str | float | int | None = None
    idempotency_key: str | None = None


class CouponReturnPayload(BaseModel):
    """现场核实尚未开闸后交回原放水联，本时段改派给改派田。"""

    operator: str | None = None
    verified_not_opened: bool = True
    note: str | None = None


class ApplicationRetainPayload(BaseModel):
    """冲突处理：原联继续给原田放水，改派申请保留。"""

    operator: str | None = None
    note: str | None = None
