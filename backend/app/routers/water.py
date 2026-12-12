"""灌溉工作台路由：东渠单时段冲突处理、核验单开闸确认与幂等回执。

业务判断全部在 ``app.services.water`` 中完成，路由只做参数承接与序列化。
"""
from __future__ import annotations

from fastapi import APIRouter

from app.schemas import ApplicationRetainPayload, CouponReturnPayload, GateOpenPayload
from app.services.water import water_workbench

router = APIRouter(prefix="/api/business/water", tags=["灌溉工作台"])


@router.get("/state")
def water_state() -> dict:
    """工作台完整局面：时段、放水联、改派申请、核验单与真实开闸确认台账。"""
    return water_workbench.get_state()


@router.post("/gate-open")
def gate_open(payload: GateOpenPayload) -> dict:
    """凭本田灌溉核验单确认实际开闸；单时段唯一授权，重复提交幂等返回同一确认。"""
    return water_workbench.submit_gate_open(payload.model_dump())


@router.post("/coupons/{coupon_code}/return")
def return_coupon(coupon_code: str, payload: CouponReturnPayload) -> dict:
    """现场核实未开闸并交回原联，本时段改派给 QT-70。"""
    return water_workbench.return_coupon(
        coupon_code=coupon_code,
        operator=payload.operator,
        verified_not_opened=payload.verified_not_opened,
        note=payload.note,
    )


@router.post("/applications/{application_code}/retain")
def retain_application(application_code: str, payload: ApplicationRetainPayload) -> dict:
    """保留 QT-70 改派申请，原联继续给 QT-7 放水。"""
    return water_workbench.retain_application(
        application_code=application_code,
        operator=payload.operator,
        note=payload.note,
    )


@router.post("/reset")
def reset_scenario() -> dict:
    """把演练场景恢复到题述初始局面（供演练与自动化核验重复使用）。"""
    return water_workbench.reset_scenario()
