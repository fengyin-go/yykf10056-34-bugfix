"""田块登记领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.field_link import filter_records_by_field


class FieldService(BaseModuleService):
    MODULE = "field"
    ENTITY = "田块"
    OPERATION_TERM = "登记田块"
    ACTION_HOLD = None
    LIST_FIELDS = ["田块编号", "面积亩", "土壤类型", "承包农户", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["田块编号", "面积亩", "土壤类型"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记田块": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def match_soil_data(self, field_id: int) -> dict:
        """地块登记 → 土壤检测匹配：根据土壤类型查找对应测土数据。"""
        from app.store import store
        field = store.find(self.MODULE, field_id)
        if not field:
            return {"ok": False, "error": f"田块 {field_id} 不存在"}
        soil_type = field.get("土壤类型", "")
        soils = store.rows("soil")
        matched = [s for s in soils if soil_type.casefold() in (s.get("登记编号", "").casefold())]
        return {
            "ok": True,
            "field_code": field.get("田块编号"),
            "soil_type": soil_type,
            "area": field.get("面积亩"),
            "matched_soil_count": len(matched),
            "soil_records": matched[:5],
        }

    def match_water_sources(self, field_id: int) -> dict:
        """地块 → 灌溉水源匹配。

        按**实际选中的田块**做精确归属筛选：田块编号判定与灌溉工作台开闸
        核验共用 ``field_link.record_belongs_to_field`` 同一份规则，
        杜绝 ``QT-7`` 被子串匹配带到 ``QT-70`` 水单。
        """
        from app.store import store
        from app.services.water import water_workbench

        field = store.find(self.MODULE, field_id)
        if not field:
            return {"ok": False, "error": f"田块 {field_id} 不存在"}
        field_code = field.get("田块编号", "")
        irrigates = store.rows("irrigate")
        related = filter_records_by_field(irrigates, field_code)
        brief = water_workbench.field_brief(field_code)
        return {
            "ok": True,
            "field_id": field_id,
            "field_code": field_code,
            "field": field,
            "match_rule": "exact-field-attribution",
            "irrigation_count": len(related),
            # 兼容旧前端/检查方读取的键名。
            "irrigations": related[:20],
            "water_orders": related,
            "water_todo": field.get("水源待办", ""),
            **brief,
        }
