"""CLI 入口：python -m warm_intro web / demo。"""
import json

import typer
import uvicorn

from warm_intro.adapters.db import init_db
from warm_intro.app.service import execute
from warm_intro.iface.config import PRODUCT

app = typer.Typer(help="Warm Intro：采购引荐台")


@app.command()
def web(host: str = "127.0.0.1", port: int = 8000) -> None:
    """启动 Web 工作台。"""
    init_db()
    uvicorn.run("warm_intro.iface.web:app", host=host, port=port, reload=False)


@app.command()
def demo(json_out: bool = False) -> None:
    """用内置样例跑一次，输出结果。"""
    data = execute(PRODUCT["sample"])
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
            for item in section["items"]:
                typer.echo(f"- {item}")


if __name__ == "__main__":
    app()
