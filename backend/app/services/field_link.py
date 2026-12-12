"""田块归属判定：全系统唯一的田块 ↔ 单据匹配规则。

田块登记的「灌溉水源匹配」与灌溉工作台的「核验单开闸校验」必须共用本模块，
避免两处各写一套包含判断导致 QT-7 串到 QT-70 的水单。

规则（按优先级）：
1. 单据带有显式归属字段（``田块编号`` / ``field_code`` 等）时，按编号**精确相等**判定；
2. 否则从单号/登记编号文本中解析 ``QT-7`` 这类编号，并按编号边界匹配，
   ``QT-7`` 不会命中 ``QT-70``（编号后紧跟数字/字母时视为另一个编号）；
3. 最后才在整份单据文本上做带边界的兜底匹配。
"""
from __future__ import annotations

import re
from typing import Any, Iterable

# 显式声明归属田块的字段名（中文业务字段与英文内部字段都兼容）。
FIELD_CODE_KEYS: tuple[str, ...] = ("田块编号", "归属田块", "目标田块", "田块代码", "field_code")

# 可能携带田块编号的单号类字段，用于从历史文本中解析归属。
CODE_TEXT_KEYS: tuple[str, ...] = (
    "登记编号",
    "单号",
    "单据编号",
    "核验单编号",
    "放水联编号",
    "水单编号",
    "编号",
)

# 形如 QT-7 / QT7 / QT—7 的田块编号。
_FIELD_CODE_PATTERN = re.compile(r"QT\s*[-—–_]?\s*(\d+)", re.IGNORECASE)

# 编号边界：前后都不能紧邻字母或数字，保证 QT-7 与 QT-70 互不串配。
_BEFORE_BOUNDARY = r"(?<![A-Z0-9])"
_AFTER_BOUNDARY = r"(?![A-Z0-9])"


def normalize_code(value: Any) -> str:
    """规范化田块编号：去空白、全角空格、统一大写与连字符。"""
    if value is None:
        return ""
    text = str(value).strip().replace("　", "").upper()
    return text.replace("—", "-").replace("–", "-").replace("_", "-")


def parse_field_code(text: Any) -> str:
    """从任意文本中解析第一个 QT-数字 田块编号，返回规范形式（如 QT-70）。"""
    if text is None:
        return ""
    match = _FIELD_CODE_PATTERN.search(str(text))
    if not match:
        return ""
    return f"QT-{match.group(1)}"


def extract_field_code(record: dict[str, Any] | None) -> str:
    """提取一张单据实际归属的田块编号；无法判定时返回空串。"""
    if not isinstance(record, dict):
        return ""
    for key in FIELD_CODE_KEYS:
        code = normalize_code(record.get(key))
        if code:
            return code
    for key in CODE_TEXT_KEYS:
        code = parse_field_code(record.get(key))
        if code:
            return code
    return ""


def code_in_text(field_code: str, text: Any) -> bool:
    """带编号边界的精确文本匹配：QT-7 不会命中 QT-70。"""
    target = normalize_code(field_code)
    if not target:
        return False
    pattern = re.compile(
        rf"{_BEFORE_BOUNDARY}{re.escape(target)}{_AFTER_BOUNDARY}",
        re.IGNORECASE,
    )
    return bool(pattern.search(str(text if text is not None else "").upper()))


def record_belongs_to_field(record: dict[str, Any] | None, field_code: Any) -> bool:
    """判定一张水单/联单/核验单是否归属指定田块（两处业务共用的唯一判定）。"""
    target = normalize_code(field_code)
    if not target or not isinstance(record, dict):
        return False
    owner = extract_field_code(record)
    if owner:
        return owner == target
    # 没有任何可解析编号时，在整份单据的标量文本里做边界兜底。
    blob = " ".join(
        str(value)
        for value in record.values()
        if isinstance(value, (str, int, float))
    )
    return code_in_text(target, blob)


def filter_records_by_field(
    records: Iterable[dict[str, Any]], field_code: Any
) -> list[dict[str, Any]]:
    """按实际选中田块精确筛选单据列表。"""
    target = normalize_code(field_code)
    if not target:
        return []
    return [row for row in records if record_belongs_to_field(row, target)]
