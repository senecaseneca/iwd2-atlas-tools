#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ctx.py check: что сломано или изменилось после мода. Читает только базы Atlas; пишет только свой базовый список.

  check --save   запомнить текущее состояние (до установки мода; перезапись - с --force)
  check          показать только новое относительно сохранённого"""
import json, os, sqlite3, time

BASE = "atlas_baseline.json"
TYPES = {"itm": "ITM", "spl": "SPL", "cre": "CRE", "dlg": "DLG", "sto": "STO", "are": "ARE", "script": "BCS"}
TITLES = {"dangling": "Ссылки на отсутствующие ресурсы", "unwritten": "Переменные читают, но не пишут (BCS и DLG; Lua не проверяется)",
          "parse": "Ошибки разбора", "test": "Проверки связей не прошли"}


def ro(d, name):
    f = os.path.join(d, name + ".db")
    return sqlite3.connect("file:%s?mode=ro" % f.replace("\\", "/"), uri=True) if os.path.isfile(f) else None


def has(c, table):
    return bool(c and c.execute("select 1 from sqlite_master where name=?", (table,)).fetchone())


def resources(d):
    """(множество (ТИП, RESREF), {ключ: sha1} или None, откуда)."""
    inv = ro(d, "atlas_inv")
    if has(inv, "instance"):
        rows = inv.execute("select upper(type), upper(resref), layer, sha1 from instance").fetchall()
        return {(t, r) for t, r, _, _ in rows}, {"%s:%s:%s" % (t, r, l): h for t, r, l, h in rows}, "atlas_inv.db"
    have, src = set(), []
    for base, table, sql in (("atlas_ext", "res", "select upper(replace(ext,'.','')), upper(resref) from res"),
                             ("atlas_bif", "bif_res", "select upper(ext), upper(resref) from bif_res")):
        c = ro(d, base)
        if has(c, table): have |= set(c.execute(sql).fetchall()); src.append(base)
    # atlas_ext.res перечисляет не все типы override; дополняем тем, что реально разобрано (override и BIF)
    for base, table, t, key in (("atlas_dlg", "dlg_file", "DLG", "res"), ("atlas_bcs", "bcs_script", "BCS", "res"), ("atlas_spl", "spl", "SPL", "resref"),
                                ("atlas_are", "are_file", "ARE", "res"), ("atlas_cre", "cre", "CRE", "resref")):
        c = ro(d, base)
        if has(c, table): have |= {(t, r[0].upper()) for r in c.execute("select %s from %s" % (key, table))}; src.append(base)
    return have, None, "+".join(src) or "нет"


def collect(d, tests):
    e = ro(d, "atlas_edges")
    if not has(e, "edge"): raise SystemExit("СТОП: нет atlas_edges.db (rebuild_all.py --only edges)")
    have, shas, src = resources(d)
    types = {t for t, _ in have}
    F, skipped = {}, []
    for pre, t in TYPES.items():
        if t not in types: skipped.append(t); continue
        for dst, by, n in e.execute("select upper(dst), min(src), count(*) from edge where dst like ? group by upper(dst)", (pre + ":%",)):
            if (t, dst.split(":", 1)[1]) not in have: F["dangling|" + dst.lower()] = "%s: ссылок %d, например из %s" % (dst.lower(), n, by)
    for var, by, n in e.execute("select dst, min(src), count(*) from edge where role='reads' and dst like 'var:%' and upper(dst) not in "
                                "(select upper(dst) from edge where role in ('writes','death_var')) group by upper(dst)"):
        F["unwritten|" + var.upper()] = "%s: читают %d раз, например %s" % (var, n, by)
    for base, table, key in (("atlas_are", "are_file", "res"), ("atlas_bcs", "bcs_script", "res"), ("atlas_dlg", "dlg_file", "res"), ("atlas_2da", "da_file", "res")):
        c = ro(d, base)
        if has(c, table) and any(r[1] == "err" for r in c.execute("pragma table_info(%s)" % table)):
            for res, err in c.execute("select %s, err from %s where coalesce(err,'') not in ('',0)" % (key, table)):
                F["parse|%s:%s" % (table, res)] = "%s %s: %s" % (table, res, err)
    n_tests = 0
    if os.path.isfile(tests):
        with open(tests, encoding="utf-8") as f:
            for line in f:
                if not line.strip() or line.startswith("#"): continue
                want, s, role, dst = line.split()[:4]
                n_tests += 1
                found = bool(e.execute("select 1 from edge where upper(src)=? and role=? and upper(dst)=? limit 1", (s.upper(), role, dst.upper())).fetchone())
                if found != (want == "+"): F["test|" + " ".join((want, s, role, dst))] = "%s %s %s: %s" % (s, role, dst, "связь пропала" if want == "+" else "связь появилась, а не должна")
    meta = dict(e.execute("select k, v from meta"))
    sources = dict(e.execute("select name, status from source"))
    mf, comps = ro(d, "atlas_manifest"), None
    if has(mf, "components"):
        comps = sorted(" ".join(str(x) for x in r) for r in mf.execute("select * from components"))
    return {"built": meta.get("built_at", "?"), "resources_from": src, "skipped": skipped, "tests": n_tests,
            "sources": sources, "findings": F, "shas": shas, "components": comps}


def show(d, save=False, force=False, limit=40, tests=None):
    tests = tests or os.path.join(os.path.dirname(os.path.abspath(__file__)), "link_tests.tsv")
    now = collect(d, tests)
    path = os.path.join(d, BASE)
    head = "базы собраны %s; список ресурсов: %s; проверок связей: %d" % (now["built"], now["resources_from"], now["tests"])
    if save:
        if os.path.isfile(path) and not force: raise SystemExit("СТОП: %s уже есть; перезаписать: check --save --force" % path)
        now["saved"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        with open(path + ".new", "w", encoding="utf-8") as f: json.dump(now, f, ensure_ascii=False)
        os.replace(path + ".new", path)
    old = None
    if not save and os.path.isfile(path):
        with open(path, encoding="utf-8") as f: old = json.load(f)
    print("# Проверка\n%s" % head)
    print("Замечание - повод посмотреть, а не доказанный дефект: часть отсутствующих имён - заготовки игры или особенности разбора.")
    if now["skipped"]: print("[?] не проверены ссылки типов (нет списка ресурсов): %s" % ", ".join(now["skipped"]))
    missing = sorted(k for k, v in now["sources"].items() if v != "ok")
    if missing: print("[?] источники связей не прочитаны: %s" % ", ".join(missing))

    def block(title, items):
        print("\n## %s: %d" % (title, len(items)))
        for x in items[:limit]: print("- " + x)
        if len(items) > limit: print("… ещё %d (увеличьте --n)" % (len(items) - limit))

    if old is None:
        for kind, title in TITLES.items():
            block(title, [v for k, v in sorted(now["findings"].items()) if k.startswith(kind + "|")])
        print("\n" + ("Сохранено как базовый список: %s" % path if save else "Базового списка нет: это всё, что есть сейчас. Запомнить: check --save"))
        return
    print("Сравнение с базовым списком от %s (базы %s). Было замечаний %d, стало %d." % (old.get("saved", "?"), old["built"], len(old["findings"]), len(now["findings"])))
    if old["built"] == now["built"]: print("[?] базы не пересобирались после сохранения: изменений игры здесь не будет видно")
    if old["sources"] != now["sources"] or old["skipped"] != now["skipped"] or old["resources_from"] != now["resources_from"]:
        print("[?] набор источников изменился: часть разницы может быть из-за этого, а не из-за мода")
    new = [k for k in now["findings"] if k not in old["findings"]]
    for kind, title in TITLES.items():
        block("Новое: " + title.lower(), [now["findings"][k] for k in sorted(new) if k.startswith(kind + "|")])
    print("\nИсчезло прежних замечаний: %d" % len([k for k in old["findings"] if k not in now["findings"]]))
    if old.get("components") is not None and now["components"] is not None:
        block("Добавлены компоненты WeiDU", sorted(set(now["components"]) - set(old["components"])))
        block("Убраны компоненты WeiDU", sorted(set(old["components"]) - set(now["components"])))
    a, b = old.get("shas"), now["shas"]
    if a is None or b is None: print("\n[?] изменения ресурсов не сравнивались: нет atlas_inv.db"); return
    block("Ресурсы добавлены", sorted(k for k in b if k not in a))
    block("Ресурсы изменены", sorted(k for k in b if k in a and a[k] != b[k]))
    block("Ресурсы удалены", sorted(k for k in a if k not in b))
