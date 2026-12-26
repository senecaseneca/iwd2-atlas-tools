#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""us_gaps.py - команды ctx.py `edges` и `gaps` поверх atlas_edges.db: связи с доказательностью и список того, что НЕ проверено."""
import os, sqlite3

SOURCE_ROLES = ("sells", "contains", "gives", "has_item", "yields", "effect_ref")


def open_edges(d):
    f = os.path.join(d, "atlas_edges.db")
    if not os.path.isfile(f): raise SystemExit("СТОП: нет atlas_edges.db (py repo\\scripts\\us_edges.py --dir <папка баз>)")
    c = sqlite3.connect("file:%s?mode=ro" % f.replace("\\", "/"), uri=True)
    return c


def ids(c, name):
    """'00POTN04' -> все ID с этим именем; 'itm:00POTN04' -> как есть."""
    n = name.strip().upper()
    if ":" in n:
        kind, rest = n.split(":", 1); return [kind.lower() + ":" + rest]
    found = []
    for k in ("itm", "cre", "spl", "script", "dlg", "are", "sto", "rt", "lua", "res"):
        x = "%s:%s" % (k, n)
        if c.execute("select 1 from edge where src=? union all select 1 from edge where dst=? limit 1", (x, x)).fetchone(): found.append(x)
    return found


def show_edges(d, name, limit=40):
    c = open_edges(d); X = ids(c, name)
    print("# Связи %s\n" % name)
    if not X: print("В atlas_edges.db связей нет. Это «нет в разобранных источниках», не «нет в игре»; см. `gaps`."); return
    for x in X:
        for title, col, other in (("исходящие", "src", "dst"), ("входящие", "dst", "src")):
            n = c.execute("select count(*) from edge where %s=?" % col, (x,)).fetchone()[0]
            if not n: continue
            print("## %s, %s: %d%s\n| роль | %s | где | доказательность | из чего |\n|---|---|---|---|---|" % (x, title, n, " (показано %d)" % limit if n > limit else "", "цель" if col == "src" else "источник"))
            for r in c.execute("select role, %s, location, evidence, rule from edge where %s=? order by role, %s limit ?" % (other, col, other), (x, limit)): print("| " + " | ".join(str(v) for v in r) + " |")
            print()


def item_sources(c, item_id):
    """Прямые источники предмета и источники через RT-ключи (до 3 уровней). -> {(роль, src, через_ключ)}"""
    out, keys, frontier = set(), set(), [item_id]
    for _ in range(3):
        nxt = []
        for t in frontier:
            for role, src in c.execute("select role, src from edge where dst=? and role in (%s)" % ",".join("?" * len(SOURCE_ROLES)), (t,) + SOURCE_ROLES):
                if src.startswith("rt:"):
                    if src not in keys: keys.add(src); nxt.append(src)
                elif role != "effect_ref": out.add((role, src, "" if t == item_id else t))
        frontier = nxt
    return out, keys


def via_keys(d, resref):
    """Источники предмета через ключи RT: [(подпись, [имена])]; None, если нет atlas_edges.db. Плюс флаг «контейнеры не прочитаны»."""
    if not os.path.isfile(os.path.join(d, "atlas_edges.db")): return None, False
    c = open_edges(d)
    src, _ = item_sources(c, "itm:" + resref.upper())
    out = []
    for role, label in (("sells", "магазинов"), ("has_item", "существ с предметом"), ("contains", "областей с контейнерами"), ("gives", "выдают (диалоги, скрипты)")):
        got = sorted({x.split(":", 1)[1] for r, x, via in src if r == role and via})
        if got: out.append((label, got))
    return out, bool(c.execute("select 1 from source where name='atlas_are.are_item' and status='missing'").fetchone())


def container_counts(d, resrefs):
    """Записи контейнеров ARE: (областей, записей, сумма q1, записей с q1=0); None, если are_item нет."""
    f = os.path.join(d, "atlas_are.db")
    if not os.path.isfile(f): return None
    c = sqlite3.connect("file:%s?mode=ro" % f.replace("\\", "/"), uri=True)
    if not c.execute("select 1 from sqlite_master where name='are_item'").fetchone(): return None
    q = "select count(distinct upper(area)), count(*), coalesce(sum(q1),0), coalesce(sum(q1=0),0) from are_item where upper(item) in (%s)" % ",".join("?" * len(resrefs))
    return c.execute(q, resrefs).fetchone()


def gaps(d, names):
    c = open_edges(d)
    print("# Пробелы: что по теме не проверено или не найдено\n")
    status = dict(c.execute("select name, status from source"))
    miss = sorted(k for k, v in status.items() if v == "missing")
    for k in miss:
        note = " — содержимое контейнеров неизвестно: пересобрать `are` и `edges`" if k == "atlas_are.are_item" else ""
        print("- [?] источник не прочитан: `%s`%s" % (k, note))
    for nm in names:
        X = ids(c, nm)
        if not X:
            print("\n## %s\n- [?] ни одной связи в разобранных источниках; проверьте написание RESREF" % nm.upper()); continue
        for x in X:
            if not x.startswith("itm:"):
                print("\n## %s\n- [?] проверки пробелов пока есть только для предметов; связи — командой `edges`" % x); continue
            src, keys = item_sources(c, x)
            roles = {}
            for role, s, via in src: roles.setdefault(role, []).append((s, via))
            print("\n## %s" % x)
            print("- найдено разных источников [F] (contains — это области): " + (", ".join("%s %d" % (r, len(v)) for r, v in sorted(roles.items())) or "источников нет") + ("; RT-ключи: " + ", ".join(sorted(keys)) if keys else ""))
            n = container_counts(d, sorted({x[4:]} | {k[3:] for k in keys}))
            if n and n[1]:
                print("- [F] контейнеры ARE: областей %d, записей %d, сумма q1 %d" % n[:3])
                if n[3]: print("- [?] записей с q1=0: %d; сколько штук даёт такая запись, не проверено" % n[3])
            if not any(r in roles for r in ("sells", "contains", "gives", "has_item")):
                print("- [?] не найдено, где взять. Не проверялось: выдача из IEex Lua и эффектами, создание движком")
            users = [r[0] for r in c.execute("select distinct src from edge where dst=? and role='uses_item' order by 1", (x,))]
            talk = [s for s in users if s.startswith("dlg:")]; users = [s for s in users if not s.startswith("dlg:")]
            if talk: print("- [F] UseItem из диалогов: %s" % ", ".join(talk))
            if not users:
                print("- [F] в разобранных BCS действия UseItem с этим предметом нет")
                continue
            runners, direct, viakey = set(), set(), set()
            for s in users:
                for (cre,) in c.execute("select src from edge where dst=? and role='runs' and src like 'cre:%'", (s,)): runners.add(cre)
            for cre in runners:
                got = {r[0] for r in c.execute("select dst from edge where src=? and role='has_item'", (cre,))}
                if x in got: direct.add(cre)
                elif got & keys: viakey.add(cre)
            print("- UseItem: скриптов %d, CRE с такими скриптами %d; из них предмет в инвентаре %d, только RT-ключ %d, ни того ни другого %d" % (len(users), len(runners), len(direct), len(viakey), len(runners) - len(direct) - len(viakey)))
            orphan = [s for s in users if not c.execute("select 1 from edge where dst=? and role='runs'", (s,)).fetchone()]
            if orphan: print("- [?] скриптов без найденного носителя: %d (%s%s)" % (len(orphan), ", ".join(orphan[:6]), " …" if len(orphan) > 6 else ""))
            if viakey: print("- [?] подменяется ли RT-ключ в инвентаре живого NPC: по коду iwd2r да, при создании предмета; в игре не проверено")
            print("- [?] пьёт ли NPC в бою на самом деле: по скриптам это только условие, не наблюдение (в тесте 20.12 гоблин не пил)")
    print("\n## Общие пробелы\n- [?] длина боевого раунда: 100 или 105 тиков\n- [?] какой файл движок берёт при нескольких копиях, кроме override поверх BIF\n- [?] выдача предметов из IEex Lua в связи не входит")
