"""灌溉安排领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class IrrigateService(BaseModuleService):
    MODULE = "irrigate"
    ENTITY = "灌溉安排"
    OPERATION_TERM = "确认灌溉"
    ACTION_HOLD = None
    LIST_FIELDS = ["灌溉日期", "灌溉方式", "水量方", "水源类型", "田块编号", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["灌溉日期", "灌溉方式", "水量方"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认灌溉": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
