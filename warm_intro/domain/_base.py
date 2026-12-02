"""领域公共工具：错误、时间、CSV 读取和结果段落。

业务层只依赖本模块，不导入数据库、Web 框架或模型 SDK。
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any

TZ = timezone(timedelta(hours=8))


class DomainError(ValueError):
    """用户可纠正的业务错误。"""


class NotFound(DomainError):
    """对象不存在。"""


class RevisionConflict(DomainError):
    """页面版本已过期，需要刷新后再提交。"""


def now_iso() -> str:
    """统一使用带 +08:00 的 ISO 时间，SQLite 里按字符串保存。"""
    return datetime.now(TZ).replace(microsecond=0).isoformat()


def rows(text: str, required: tuple[str, ...], label: str) -> list[dict[str, str]]:
    """读取一段 CSV 文本；旧版 CSV 入口继续使用。"""
    text = text.strip()
    if not text:
        raise DomainError(f"{label}为空")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise DomainError(f"{label}缺少表头")
    missing = [name for name in required if name not in reader.fieldnames]
    if missing:
        raise DomainError(f"{label}缺少列：{', '.join(missing)}")
    return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in reader]


def table_section(heading: str, columns: list[str], data: list[list[Any]]) -> dict[str, Any]:
    return {"heading": heading, "type": "table", "columns": columns, "rows": data}


def list_section(heading: str, items: list[str]) -> dict[str, Any]:
    return {"heading": heading, "type": "list", "items": items}


def finish(
    status: str,
    title: str,
    summary: str,
    metrics: list[dict[str, Any]],
    sections: list[dict[str, Any]],
    csv_name: str,
    header: list[str],
    data: list[list[Any]],
) -> dict[str, Any]:
    """旧版 CSV 工作流的统一返回结构。"""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows(data)
    return {
        "status": status,
        "title": title,
        "summary": summary,
        "metrics": metrics,
        "sections": sections,
        "artifact": {"name": csv_name, "content": out.getvalue()},
        "raw": {"rows": data},
    }
