"""灌溉工作台领域服务：东渠单时段冲突、核验单开闸授权与幂等真实确认。

业务不变量：
1. 田块匹配与核验单归属共用 ``field_link.record_belongs_to_field`` 一份判定；
2. 同一放水时段（slot）只允许一次实际用水授权生效，开闸确认在
   ``BEGIN IMMEDIATE`` 多模块事务 + 进程锁内完成，两田并发提交只有一次成功；
3. 同一核验单 / 同一幂等键的重复提交只返回同一次真实确认
   （确认单号、时刻、实放水量不变）；
4. 原联一旦真实放水，原田、时刻、实放水量冻结，交回/改派只能影响未开闸用水；
5. 交回原联（现场核实未开闸）会把时段优先级切换给改派田并作废原核验单，
   否则原联继续有效、改派申请保留，优先级仍在原田 QT-7。
"""
from __future__ import annotations

import threading
from copy import deepcopy
from datetime import datetime
from typing import Any

from app.seed import SEED_ROWS, WATER_WORKBENCH_STATE
from app.services.field_link import normalize_code, record_belongs_to_field
from app.store import store

STATE_MODULE = "water_workbench"
STATE_ROW_ID = 1
FIELD_MODULE = "field"
IRRIGATE_MODULE = "irrigate"

# 进程内串行化：与 SQLite BEGIN IMMEDIATE 共同保证并发开闸只有一次落盘。
_GATE_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _canonical_field_todo(field_code: str) -> str:
    for row in SEED_ROWS[FIELD_MODULE]:
        if normalize_code(row.get("田块编号")) == normalize_code(field_code):
            return str(row.get("水源待办", ""))
    return ""


class WaterWorkbenchService:
    # ---- 读取 -----------------------------------------------------------------

    def _read_container(self) -> dict[str, Any]:
        rows = store.rows(STATE_MODULE)
        container = next((r for r in rows if r.get("id") == STATE_ROW_ID), None)
        if container is None:  # 理论上 ensure_scenario 已兜底
            container = {"id": STATE_ROW_ID, "state": deepcopy(WATER_WORKBENCH_STATE)}
            rows.append(container)
        return container

    def get_state(self) -> dict[str, Any]:
        state = self._read_container().get("state", {})
        return {"ok": True, "state": state, "server_time": _now()}

    def field_brief(self, field_code: Any) -> dict[str, Any]:
        """某田块在灌溉工作台中的水单联单、核验单、改派申请、时段与确认。"""
        state = self._read_container().get("state", {})
        code = normalize_code(field_code)
        coupons = [c for c in state.get("coupons", []) if record_belongs_to_field(c, code)]
        tickets = [t for t in state.get("tickets", []) if record_belongs_to_field(t, code)]
        applications = [
            a
            for a in state.get("applications", [])
            if code in {normalize_code(a.get("from_field_code")), normalize_code(a.get("to_field_code"))}
        ]
        confirmations = [
            c for c in state.get("confirmations", []) if record_belongs_to_field(c, code)
        ]
        slot_codes = {
            doc.get("slot_code")
            for doc in [*coupons, *tickets, *applications, *confirmations]
            if doc.get("slot_code")
        }
        slots = [s for s in state.get("slots", []) if s.get("code") in slot_codes]
        return {
            "water_slot": slots[0] if slots else (state.get("slots", [None])[0] if state.get("slots") else None),
            "water_slots": slots,
            "water_coupons": coupons,
            "water_tickets": tickets,
            "water_applications": applications,
            "water_confirmations": confirmations,
        }

    # ---- 场景初始化 / 重置 ----------------------------------------------------

    def ensure_scenario(self) -> dict[str, int]:
        """幂等补全 QT-7/QT-70 演练场景（对旧数据库启动也安全）。"""
        added = {"water_state": 0, "fields": 0, "irrigates": 0}
        with store.edit_many([STATE_MODULE, FIELD_MODULE, IRRIGATE_MODULE]) as snap:
            wb_rows = snap[STATE_MODULE]
            if not any(r.get("id") == STATE_ROW_ID for r in wb_rows):
                wb_rows.append(
                    {
                        "id": STATE_ROW_ID,
                        "status": "待开闸",
                        "pending": True,
                        "abnormal": False,
                        "登记编号": "WATER-WORKBENCH-0001",
                        "state": deepcopy(WATER_WORKBENCH_STATE),
                    }
                )
                added["water_state"] += 1

            field_rows = snap[FIELD_MODULE]
            existing_codes = {normalize_code(r.get("田块编号")) for r in field_rows}
            for canonical in SEED_ROWS[FIELD_MODULE]:
                if canonical.get("id") in (4, 5) and normalize_code(canonical.get("田块编号")) not in existing_codes:
                    field_rows.append(deepcopy(canonical))
                    existing_codes.add(normalize_code(canonical.get("田块编号")))
                    added["fields"] += 1

            irrigate_rows = snap[IRRIGATE_MODULE]
            existing_orders = {str(r.get("登记编号")) for r in irrigate_rows}
            for canonical in SEED_ROWS[IRRIGATE_MODULE]:
                if canonical.get("id") in (4, 5) and canonical.get("登记编号") not in existing_orders:
                    irrigate_rows.append(deepcopy(canonical))
                    existing_orders.add(canonical.get("登记编号"))
                    added["irrigates"] += 1
        return added

    def reset_scenario(self) -> dict[str, Any]:
        """恢复题述初始局面：未开闸的原联、待处理改派、两张初始核验单与田块待办。"""
        with _GATE_LOCK, store.edit_many([STATE_MODULE, FIELD_MODULE]) as snap:
            wb_rows = snap[STATE_MODULE]
            container = next((r for r in wb_rows if r.get("id") == STATE_ROW_ID), None)
            if container is None:
                container = {"id": STATE_ROW_ID}
                wb_rows.append(container)
            container["state"] = deepcopy(WATER_WORKBENCH_STATE)
            container["status"] = "待开闸"
            container["pending"] = True

            field_rows = snap[FIELD_MODULE]
            for canonical in SEED_ROWS[FIELD_MODULE]:
                if canonical.get("id") not in (4, 5):
                    continue
                for index, row in enumerate(field_rows):
                    if row.get("id") == canonical["id"] or normalize_code(row.get("田块编号")) == normalize_code(
                        canonical.get("田块编号")
                    ):
                        field_rows[index] = deepcopy(canonical)
                        break
                else:
                    field_rows.append(deepcopy(canonical))
        return {"ok": True, "message": "灌溉冲突演练场景已重置为初始局面", "state": deepcopy(WATER_WORKBENCH_STATE)}

    # ---- 开闸确认（核心） -----------------------------------------------------

    def submit_gate_open(self, payload: dict[str, Any]) -> dict[str, Any]:
        ticket_code = str(payload.get("ticket_code") or "").strip()
        field_id = payload.get("field_id")
        field_code = str(payload.get("field_code") or "").strip()
        operator = str(payload.get("operator") or "").strip()
        volume = payload.get("volume")
        idem_key = str(payload.get("idempotency_key") or "").strip() or None

        if not ticket_code:
            return {"ok": False, "message": "缺少灌溉核验单编号，无法确认实际开闸"}

        field = self._resolve_field(field_id, field_code)
        if field is None:
            return {"ok": False, "message": "未找到实际选中的田块；请从对应田块行打开水源匹配后再提交开闸"}
        target_code = normalize_code(field.get("田块编号"))
        if not operator:
            operator = str(field.get("负责人") or "管水员")

        with _GATE_LOCK, store.edit_many([STATE_MODULE, FIELD_MODULE]) as snap:
            state = self._state_from_snapshot(snap[STATE_MODULE])

            ticket = self._find_by_code(state.get("tickets", []), ticket_code)
            if ticket is None:
                return {"ok": False, "message": f"灌溉核验单 {ticket_code} 不存在或已归档"}

            # 他田凭据拦截：共用田块归属判定。
            if not record_belongs_to_field(ticket, target_code):
                owner = ticket.get("field_code") or "其他田块"
                return {
                    "ok": False,
                    "message": (
                        f"核验单 {ticket.get('code')} 归属田块 {owner}，"
                        f"不是当前选中田块 {target_code} 的凭据，禁止持他田核验单开闸"
                    ),
                }

            # 幂等：同一幂等键或同一张核验单已有真实确认时，原样返回那一次确认。
            replay = self._find_existing_confirmation(state, idem_key, ticket.get("code"))
            if replay is not None:
                return {
                    "ok": True,
                    "idempotent": True,
                    "message": f"重复提交未产生新授权，返回同一次真实开闸确认 {replay['confirmation_no']}",
                    "confirmation": deepcopy(replay),
                    "state": self._public_state(state),
                }

            ticket_status = ticket.get("status", "")
            if ticket_status in ("已作废", "已过期"):
                return {
                    "ok": False,
                    "message": (
                        f"核验单 {ticket.get('code')} 已{ticket_status}"
                        + (f"（{ticket.get('void_reason')}）" if ticket.get("void_reason") else "")
                        + "，不能再用于开闸"
                    ),
                }
            if ticket_status == "已使用":
                return {
                    "ok": False,
                    "message": f"核验单 {ticket.get('code')} 已使用，且未找到对应真实确认，请勿重复开闸",
                }
            if ticket_status == "待生效":
                app = self._application_for_ticket(state, ticket)
                app_desc = f"改派申请 {app.get('code')} 尚未生效" if app else "本时段改派尚未处理"
                return {
                    "ok": False,
                    "message": (
                        f"核验单 {ticket.get('code')} 尚待改派生效（{app_desc}）；"
                        "需现场核实原联未开闸并交回后，本时段改派田方可凭单开闸"
                    ),
                }

            slot = self._find_by_code(state.get("slots", []), ticket.get("slot_code"))
            if slot is None:
                return {"ok": False, "message": f"核验单 {ticket.get('code')} 关联的放水时段不存在"}

            # 单时段唯一授权：已有真实开闸确认时，任何其他凭据都不能再生效。
            effective_no = slot.get("effective_confirmation_no")
            if effective_no:
                existing = self._find_confirmation_by_no(state, effective_no)
                if existing is not None:
                    return {
                        "ok": False,
                        "message": (
                            f"本时段 {slot.get('canal')} 放水授权已由田块 {existing.get('field_code')} "
                            f"凭核验单 {existing.get('ticket_code')} 实际生效"
                            f"（确认单 {existing.get('confirmation_no')}，时刻 {existing.get('opened_at')}，"
                            f"实放水量 {existing.get('volume')} 方）；同一放水时段只能有一次实际用水授权"
                        ),
                        "existing_confirmation": deepcopy(existing),
                    }

            # 放水优先级守卫：冲突未按改派处理前，只有当前优先级田块可开闸。
            priority = normalize_code(slot.get("priority_field_code"))
            ticket_owner = normalize_code(ticket.get("field_code"))
            if priority and ticket_owner != priority:
                return {
                    "ok": False,
                    "message": (
                        f"本时段放水优先级当前归属原田 {priority}（原联有效）；"
                        f"{ticket_owner} 的改派申请尚未生效，不能凭当前核验单开闸。"
                        "如现场核实原联尚未开闸，可交回原联把本时段改派给改派田"
                    ),
                }

            coupon = self._find_by_code(state.get("coupons", []), ticket.get("coupon_code")) if ticket.get("coupon_code") else None
            volume_text = self._resolve_volume(volume, coupon, target_code, state)
            opened_at = _now()
            seq = len(state.get("confirmations", [])) + 1
            confirmation_no = f"KZ-{slot.get('date', opened_at[:10]).replace('-', '')}-{seq:03d}"
            confirmation = {
                "confirmation_no": confirmation_no,
                "idempotency_key": idem_key or f"ticket:{ticket.get('code')}",
                "ticket_code": ticket.get("code"),
                "coupon_code": ticket.get("coupon_code"),
                "application_code": ticket.get("application_code"),
                "slot_code": slot.get("code"),
                "canal": slot.get("canal"),
                "slot_label": slot.get("label"),
                "slot_date": slot.get("date"),
                "slot_start": slot.get("start"),
                "slot_end": slot.get("end"),
                "field_id": field.get("id"),
                "field_code": target_code,
                "operator": operator,
                "opened_at": opened_at,
                "volume": volume_text,
                "status": "已真实放水",
            }
            state.setdefault("confirmations", []).append(confirmation)

            ticket["status"] = "已使用"
            ticket["used_confirmation_no"] = confirmation_no

            if coupon is not None:
                coupon["status"] = "已放水"
                coupon["confirmation_no"] = confirmation_no
                coupon["released_at"] = opened_at
                coupon["actual_volume"] = volume_text

            slot["status"] = "已开闸"
            slot["effective_confirmation_no"] = confirmation_no
            slot["opened_at"] = opened_at
            slot["conflict_status"] = f"已由 {target_code} 实际开闸"

            todo = (
                f"{slot.get('label')} 已实际开闸：凭本田灌溉核验单 {ticket.get('code')} 确认，"
                f"授权确认单 {confirmation_no}，开闸时刻 {opened_at}，实放水量 {volume_text} 方；"
                "本时段用水授权已生效，重复提交只返回本确认。"
            )
            self._set_field_todo(snap[FIELD_MODULE], field.get("id"), target_code, todo)

            return {
                "ok": True,
                "idempotent": False,
                "message": (
                    f"开闸确认成功：{target_code} 持核验单 {ticket.get('code')} 已确认 {slot.get('canal')} "
                    f"本时段实际开闸，授权确认单 {confirmation_no}"
                ),
                "confirmation": confirmation,
                "state": self._public_state(state),
            }

    # ---- 冲突处理：交回原联（改派生效） / 保留改派（原联继续） ---------------

    def return_coupon(
        self,
        coupon_code: str,
        operator: str | None = None,
        verified_not_opened: bool = True,
        note: str | None = None,
    ) -> dict[str, Any]:
        code = str(coupon_code or "").strip()
        who = str(operator or "").strip() or "现场管水员"
        if not verified_not_opened:
            return {"ok": False, "message": "交回原联前必须现场核实本时段尚未开闸，并勾选核实声明"}

        with _GATE_LOCK, store.edit_many([STATE_MODULE, FIELD_MODULE]) as snap:
            state = self._state_from_snapshot(snap[STATE_MODULE])
            coupon = self._find_by_code(state.get("coupons", []), code)
            if coupon is None:
                return {"ok": False, "message": f"放水联 {code} 不存在"}

            slot = self._find_by_code(state.get("slots", []), coupon.get("slot_code"))
            effective_no = slot.get("effective_confirmation_no") if slot else None
            if coupon.get("confirmation_no") or coupon.get("status") == "已放水" or effective_no:
                existing = self._find_confirmation_by_no(state, coupon.get("confirmation_no") or effective_no)
                detail = ""
                if existing:
                    detail = (
                        f"原田 {existing.get('field_code')}、开闸时刻 {existing.get('opened_at')}、"
                        f"实放水量 {existing.get('volume')} 方均保持不变"
                    )
                return {
                    "ok": False,
                    "message": f"原联 {code} 已经真实放水，不能交回或改派；{detail}。后续改派只影响未开闸用水",
                    "existing_confirmation": deepcopy(existing) if existing else None,
                }

            if coupon.get("status") == "已交回":
                return {"ok": False, "message": f"原联 {code} 已交回，冲突处理已生效，请勿重复操作"}

            now = _now()
            coupon["status"] = "已交回"
            coupon["returned_at"] = now
            coupon["return_operator"] = who
            coupon["return_verified_not_opened"] = True
            coupon["return_note"] = note or "现场核实尚未开闸，交回原联，本时段改给改派田"

            # 原联核验单一律作废，保证原田不能再拿该凭据开闸。
            for ticket in state.get("tickets", []):
                if ticket.get("coupon_code") == code and ticket.get("status") in ("有效", "待生效"):
                    ticket["status"] = "已作废"
                    ticket["void_reason"] = "原联已现场核实未开闸并交回，本时段改派"

            application = self._pending_application_for_slot(state, coupon.get("slot_code"), coupon.get("field_code"))
            new_priority = normalize_code(application.get("to_field_code")) if application else None
            if application is not None:
                application["status"] = "已生效"
                application["decided_at"] = now
                application["decision_by"] = who
                application["decision"] = "现场核实原联未开闸并交回，本时段改派给 " + str(application.get("to_field_code"))

            if slot is not None:
                if new_priority:
                    slot["priority_field_code"] = new_priority
                slot["conflict_status"] = "改派已生效（原联已交回）"

            # 激活改派田核验单。
            if new_priority:
                for ticket in state.get("tickets", []):
                    if (
                        normalize_code(ticket.get("field_code")) == new_priority
                        and ticket.get("slot_code") == coupon.get("slot_code")
                        and ticket.get("status") == "待生效"
                    ):
                        ticket["status"] = "有效"
                        ticket["activated_at"] = now
                        if application is not None and not ticket.get("application_code"):
                            ticket["application_code"] = application.get("code")

            self._set_field_todo(
                snap[FIELD_MODULE],
                None,
                coupon.get("field_code"),
                f"东渠时段冲突已处理：现场核实尚未开闸，原联 {code} 已交回，本时段改派 {new_priority or '改派田'}；"
                "本田核验单已作废，不能再凭原核验单开闸。",
            )
            if new_priority:
                new_ticket = next(
                    (t for t in state.get("tickets", []) if normalize_code(t.get("field_code")) == new_priority
                    and t.get("slot_code") == coupon.get("slot_code")),
                    None,
                )
                self._set_field_todo(
                    snap[FIELD_MODULE],
                    None,
                    new_priority,
                    f"东渠时段改派已生效：原联 {code} 已交回，本时段由 {new_priority} 实际开闸，"
                    f"请持本田核验单 {new_ticket.get('code') if new_ticket else ''} 提交开闸确认。",
                )

            return {
                "ok": True,
                "message": f"原联 {code} 已交回（{who} 现场核实未开闸），本时段放水优先级切换为 {new_priority}",
                "priority_field_code": new_priority,
                "state": self._public_state(state),
            }

    def retain_application(
        self,
        application_code: str,
        operator: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        code = str(application_code or "").strip()
        who = str(operator or "").strip() or "调度员"
        with _GATE_LOCK, store.edit_many([STATE_MODULE, FIELD_MODULE]) as snap:
            state = self._state_from_snapshot(snap[STATE_MODULE])
            application = self._find_by_code(state.get("applications", []), code)
            if application is None:
                return {"ok": False, "message": f"改派申请 {code} 不存在"}
            slot = self._find_by_code(state.get("slots", []), application.get("slot_code"))
            if slot and slot.get("effective_confirmation_no"):
                existing = self._find_confirmation_by_no(state, slot["effective_confirmation_no"])
                return {
                    "ok": False,
                    "message": "本时段已经实际开闸，冲突处理不能改变真实放水结果",
                    "existing_confirmation": deepcopy(existing) if existing else None,
                }
            if application.get("status") == "已保留":
                return {"ok": True, "idempotent": True, "message": f"改派申请 {code} 已处于保留状态，原联继续放水", "state": self._public_state(state)}

            now = _now()
            application["status"] = "已保留"
            application["decided_at"] = now
            application["decision_by"] = who
            application["decision"] = note or "原联继续给原田放水，QT-70 保留改派申请"
            if slot is not None:
                slot["priority_field_code"] = normalize_code(application.get("from_field_code")) or slot.get("priority_field_code")
                slot["conflict_status"] = "原联继续放水，改派申请保留"

            from_code = normalize_code(application.get("from_field_code"))
            from_ticket = next(
                (
                    t.get("code")
                    for t in state.get("tickets", [])
                    if normalize_code(t.get("field_code")) == from_code
                ),
                "",
            )
            self._set_field_todo(
                snap[FIELD_MODULE],
                None,
                application.get("from_field_code"),
                f"冲突处理决定：原联继续给 {application.get('from_field_code')} 放水，改派申请保留；"
                f"持本田核验单 {from_ticket} 确认实际开闸。",
            )
            self._set_field_todo(
                snap[FIELD_MODULE],
                None,
                application.get("to_field_code"),
                f"东渠时段改派申请 {code} 已保留：本时段仍由原田 {application.get('from_field_code')} 持原联放水，"
                "改派未生效，本田核验单暂不可用于本时段开闸。",
            )
            return {
                "ok": True,
                "message": f"已决定原联继续给 {application.get('from_field_code')} 放水，改派申请 {code} 保留",
                "state": self._public_state(state),
            }

    # ---- 内部工具 -------------------------------------------------------------

    @staticmethod
    def _state_from_snapshot(wb_rows: list[dict[str, Any]]) -> dict[str, Any]:
        container = next((r for r in wb_rows if r.get("id") == STATE_ROW_ID), None)
        if container is None:
            container = {"id": STATE_ROW_ID, "state": deepcopy(WATER_WORKBENCH_STATE)}
            wb_rows.append(container)
        container.setdefault("state", deepcopy(WATER_WORKBENCH_STATE))
        return container["state"]

    @staticmethod
    def _public_state(state: dict[str, Any]) -> dict[str, Any]:
        return deepcopy(state)

    @staticmethod
    def _find_by_code(items: list[dict[str, Any]], code: str | None) -> dict[str, Any] | None:
        if not code:
            return None
        wanted = str(code).strip().casefold()
        return next((item for item in items if str(item.get("code", "")).strip().casefold() == wanted), None)

    def _resolve_field(self, field_id: Any, field_code: str) -> dict[str, Any] | None:
        if field_id not in (None, ""):
            try:
                field = store.find(FIELD_MODULE, int(field_id))
                if field is not None:
                    return field
            except (TypeError, ValueError):
                return None
        if field_code:
            return next(
                (row for row in store.rows(FIELD_MODULE) if normalize_code(row.get("田块编号")) == normalize_code(field_code)),
                None,
            )
        return None

    @staticmethod
    def _find_existing_confirmation(
        state: dict[str, Any], idem_key: str | None, ticket_code: str | None
    ) -> dict[str, Any] | None:
        for conf in state.get("confirmations", []):
            if idem_key and conf.get("idempotency_key") == idem_key:
                return conf
            if ticket_code and conf.get("ticket_code", "").casefold() == str(ticket_code).casefold():
                return conf
        return None

    @staticmethod
    def _find_confirmation_by_no(state: dict[str, Any], no: str | None) -> dict[str, Any] | None:
        return next((c for c in state.get("confirmations", []) if c.get("confirmation_no") == no), None)

    @staticmethod
    def _application_for_ticket(state: dict[str, Any], ticket: dict[str, Any]) -> dict[str, Any] | None:
        app_code = ticket.get("application_code")
        if app_code:
            found = WaterWorkbenchService._find_by_code(state.get("applications", []), app_code)
            if found:
                return found
        return WaterWorkbenchService._pending_application_for_slot(
            state, ticket.get("slot_code"), ticket.get("field_code")
        )

    @staticmethod
    def _pending_application_for_slot(
        state: dict[str, Any], slot_code: str | None, from_field_code: Any = None
    ) -> dict[str, Any] | None:
        candidates = [
            a
            for a in state.get("applications", [])
            if a.get("slot_code") == slot_code and a.get("status") == "待处理"
        ]
        if from_field_code:
            wanted = normalize_code(from_field_code)
            matched = [a for a in candidates if normalize_code(a.get("from_field_code")) == wanted]
            if matched:
                return matched[0]
        return candidates[0] if candidates else None

    @staticmethod
    def _resolve_volume(volume: Any, coupon: dict[str, Any] | None, field_code: str, state: dict[str, Any]) -> str:
        if volume not in (None, ""):
            return str(volume).strip()
        if coupon and coupon.get("planned_volume") not in (None, ""):
            return str(coupon["planned_volume"]).strip()
        # 改派田没有联单时，回退到该田灌溉水单登记的水量方。
        from app.services.field_link import filter_records_by_field
        from app.store import store

        orders = filter_records_by_field(store.rows(IRRIGATE_MODULE), field_code)
        for order in orders:
            if order.get("水量方") not in (None, ""):
                return str(order["水量方"]).strip()
        return ""

    @staticmethod
    def _set_field_todo(field_rows: list[dict[str, Any]], field_id: Any, field_code: Any, todo: str) -> None:
        target_id = int(field_id) if field_id not in (None, "") else None
        target_code = normalize_code(field_code)
        for row in field_rows:
            if (target_id is not None and row.get("id") == target_id) or (
                target_code and normalize_code(row.get("田块编号")) == target_code
            ):
                row["水源待办"] = todo
                return


water_workbench = WaterWorkbenchService()
