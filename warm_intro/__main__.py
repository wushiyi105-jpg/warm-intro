"""CLI 入口：python -m warm_intro web / seed / export / doctor / summary / demo。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import typer
import uvicorn

from warm_intro.adapters import db
from warm_intro.app import service
from warm_intro.app.service import execute
from warm_intro.iface.config import PRODUCT

app = typer.Typer(help="Warm Intro：双方同意后的引荐工作台")


@app.command()
def web(host: str = "127.0.0.1", port: int = 8000) -> None:
    """启动 Web 工作台。"""
    db.init_db()
    uvicorn.run("warm_intro.iface.web:app", host=host, port=port, reload=False)


@app.command()
def seed(reset: bool = typer.Option(False, "--reset", help="清空业务表并重建样例数据")) -> None:
    """写入样例数据；默认只在空库时写。"""
    db.init_db()
    if reset:
        db.reset_database()
    else:
        db.seed_database()
    typer.echo("seeded " + json.dumps(db.summary_counts(), ensure_ascii=False))


@app.command()
def export(out: Path = typer.Option(Path("examples"), "--out", help="导出目录")) -> None:
    """生成本轮 CSV/Markdown/JSON/ZIP 产物并写入 out。"""
    db.init_db()
    exports = service.build_exports()
    target = Path(out)
    target.mkdir(parents=True, exist_ok=True)
    for name, data in exports["files"].items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (target / "warm-intro-pack.zip").write_bytes(exports["pack"])
    typer.echo(f"exported {len(exports['files'])} files + pack to {target}")
    typer.echo(f"pack sha256 {__import__('hashlib').sha256(exports['pack']).hexdigest()}")


@app.command()
def doctor() -> None:
    """检查版本、数据库表与关键计数。"""
    db.init_db()
    counts = db.summary_counts()
    typer.echo(f"version={PRODUCT['version']}")
    typer.echo(f"db={db.DB_PATH}")
    typer.echo(
        f"status=ok members={counts['members']} matches={counts['matches']} "
        f"drafts={counts['active_drafts']} unlocked={counts['contact_unlocked']}"
    )


@app.command()
def summary(as_json: bool = typer.Option(False, "--json", help="输出 JSON")) -> None:
    """输出工作台计数。"""
    db.init_db()
    counts = db.summary_counts()
    if as_json:
        typer.echo(json.dumps(counts, ensure_ascii=False, indent=2))
        return
    typer.echo(" · ".join(f"{key}={value}" for key, value in counts.items()))


@app.command()
def demo(json_out: bool = False) -> None:
    """用内置旧版样例跑一次 CSV 核对，验证兼容入口。"""
    data = execute(cast(dict[str, Any], PRODUCT["sample"]))
    if json_out:
        typer.echo(json.dumps(data["result"], ensure_ascii=False, indent=2))
        return
    typer.echo(data["result"]["summary"])
    for section in data["result"]["sections"]:
        typer.echo(f"\n## {section['heading']}")
        if section.get("type") == "table":
            for row in section["rows"]:
                typer.echo(" | ".join(str(v) for v in row))
        elif section.get("type") == "list":
            for item in section.get("items", []):
                typer.echo(f"- {item}")


if __name__ == "__main__":
    app()
