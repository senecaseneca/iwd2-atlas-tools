#!/usr/bin/env python3
# atlas_mcp.py: локальный MCP-сервер Atlas (только чтение) поверх ctx.py. Нужен пакет: py -m pip install "mcp>=1.10,<2"
#   py atlas_mcp.py --dir C:\Games\IWD2_Atlas_Tools                     # локально: http://127.0.0.1:8765/<секрет>/mcp
#   py atlas_mcp.py --dir ... --funnel                                   # то же + принимать запросы через Tailscale Funnel (имя берётся у tailscale)
# Секрет адреса создаётся один раз в <dir>\atlas_mcp_secret.txt; не публиковать.
import argparse, difflib, json, os, secrets, subprocess, sys
from typing import Literal
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

ap = argparse.ArgumentParser(); ap.add_argument("--dir", default="."); ap.add_argument("--port", type=int, default=8765)
ap.add_argument("--host", default="", help="внешнее имя (Tailscale Funnel)")
ap.add_argument("--funnel", action="store_true", help="взять внешнее имя у tailscale")
a = ap.parse_args()
if a.funnel and not a.host:
    try: a.host = json.loads(subprocess.run(["tailscale", "status", "--json"], capture_output=True, timeout=20, encoding="utf-8", check=True).stdout)["Self"]["DNSName"].rstrip(".")
    except Exception as e: sys.exit(f"СТОП: не получил имя от tailscale ({e}); задай --host имя-пк.имя-сети.ts.net")
    if not a.host: sys.exit("СТОП: tailscale не дал имя (включён ли MagicDNS?)")
CTX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ctx.py")
if not os.path.isfile(os.path.join(a.dir, "atlas_cre.db")): sys.exit(f"СТОП: нет баз в {a.dir}")

sp = os.path.join(a.dir, "atlas_mcp_secret.txt")
if not os.path.isfile(sp): open(sp, "w").write(secrets.token_urlsafe(24))
SECRET = open(sp).read().strip()
if len(SECRET) < 20: sys.exit(f"СТОП: слишком короткий секрет в {sp}")

PAGE, TIMEOUT, ROWS = 6000, 60, 200  # символов на ответ, секунд на запрос, строк SQL

def run(*args):
    """ctx.py отдельным процессом: изоляция и жёсткий лимит времени. Аргументы не проходят через shell."""
    try:
        p = subprocess.run([sys.executable, CTX, "--dir", a.dir, *args], capture_output=True, timeout=TIMEOUT,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"}, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired: raise ValueError(f"запрос дольше {TIMEOUT} с прерван, сузь его")
    if p.returncode:
        err = (p.stderr.strip().splitlines() or ["ошибка ctx.py"])[-1]
        raise ValueError(err.replace(a.dir, "<dir>")[:500])
    return p.stdout

def page(text, offset=0):
    offset = max(offset, 0); part = text[offset:offset + PAGE]
    if offset + PAGE < len(text):
        cut = part.rfind("\n")
        if cut > PAGE // 2: part = part[:cut + 1]
        part += f"\n[неполный ответ: показано до {offset + len(part)} из {len(text)} символов; дальше offset={offset + len(part)}]"
    return part or "пусто"

def val(v):  # значение пользователя не должно читаться как опция ctx.py
    v = v.strip()
    if not v or v.startswith("-"): raise ValueError("пустое значение или начинается с '-'")
    return v

sec = TransportSecuritySettings(enable_dns_rebinding_protection=True,
    allowed_hosts=[f"127.0.0.1:{a.port}", f"localhost:{a.port}"] + ([a.host, a.host + ":443"] if a.host else []),
    allowed_origins=["https://claude.ai"])
mcp = FastMCP("IWD2 Atlas", host="127.0.0.1", port=a.port, streamable_http_path=f"/{SECRET}/mcp",
              stateless_http=True, json_response=True, transport_security=sec, log_level="WARNING")
RO = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
def tool(f): return mcp.tool(annotations=RO, structured_output=False)(f)

@tool
def atlas_manifest(part: Literal["summary", "components", "tables"] = "summary", offset: int = 0) -> str:
    """Сборка игры: summary — кратко, components — компоненты WeiDU, tables — число строк в таблицах."""
    return page(run("manifest", "--part", part), offset)

@tool
def atlas_schema(table: str = "") -> str:
    """Таблицы и колонки. table — одна таблица, иначе все."""
    return page(run("schema", *([val(table)] if table else [])))

@tool
def atlas_search(text: str, kind: str = "", offset: int = 0) -> str:
    """Поиск по resref или имени. kind: CRE, ITM, SPL, STO, ARE, BCS, DLG."""
    return page(run("search", *(["--kind", val(kind)] if kind else []), "--", val(text)), offset)

@tool
def atlas_query(sql: str, offset: int = 0) -> str:
    """Один SELECT (SQLite), не более 200 строк. Базы: main(cre), e, s, b, r, k, d, g, x, u."""
    return page(run("sql", "--limit", str(ROWS), "--", val(sql)), offset)

@tool
def atlas_relations(name: str, mode: Literal["info", "refs", "impact", "chain", "var", "script", "similar"] = "info", offset: int = 0) -> str:
    """По resref (или имени переменной для var): info — карточка, refs — кто ссылается, impact — что затронет правка, chain — цепочка скриптов, script — текст, similar — похожие."""
    cmd = "get" if mode == "info" else mode
    return page(run(cmd, "--", val(name)), offset)

@tool
def atlas_compare(a_resref: str, b_resref: str) -> str:
    """Различия карточек двух ресурсов."""
    x, y = (run("get", "--", val(r)).splitlines() for r in (a_resref, b_resref))
    return page("\n".join(difflib.unified_diff(x, y, a_resref, b_resref, lineterm="", n=1)) or "различий в карточках нет")

if __name__ == "__main__":
    print(f"Atlas MCP (только чтение). Локально: http://127.0.0.1:{a.port}/{SECRET}/mcp")
    if a.host: print(f"Для Claude: https://{a.host}/{SECRET}/mcp")
    print("Остановить: Ctrl+C", flush=True)
    mcp.run(transport="streamable-http")
