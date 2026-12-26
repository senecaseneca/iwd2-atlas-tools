#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Команда ctx.py `engine`: что делает действие/триггер/опкод и патчит ли его IEex (по atlas_engine.db)."""
import os, re, sqlite3


def show(d, query, limit=15):
    f = os.path.join(d, "atlas_engine.db")
    if not os.path.isfile(f): raise SystemExit("СТОП: нет atlas_engine.db (py repo\\scripts\\us_engine.py --dir <папка баз> --iwd2r <клон> --iesdp <клон>)")
    c = sqlite3.connect("file:%s?mode=ro" % f.replace("\\", "/"), uri=True)
    q, kind = query.strip(), None
    m = re.match(r"(action|trigger|opcode|действие|триггер|опкод):(.+)$", q, re.I)
    if m: kind, q = {"действие": "action", "триггер": "trigger", "опкод": "opcode"}.get(m[1].lower(), m[1].lower()), m[2]
    if re.match(r"(0x[0-9a-fA-F]+|\d+)$", q):
        where, args = "id=?", [int(q, 0) if q.lower().startswith("0x") else int(q)]
    else:
        where, args = "(lower(name)=? or lower(name) like ? or lower(name) like ?)", [q.lower(), q.lower() + "(%", "%/ " + q.lower() + "(%"]
        if not c.execute("select 1 from entry where " + where, args).fetchone():
            where, args = "lower(name) like ?", ["%" + q.lower() + "%"]
    if kind: where += " and kind=?"; args.append(kind)
    keys = c.execute("select distinct kind, id from entry where %s order by kind, id" % where, args).fetchall()
    meta = dict(c.execute("select k, v from meta"))
    print("# Движок: %s\nИсточник: iwd2r %s, ВАНИЛЬНЫЙ движок восстановлен [F кода, не V]; для ReBuild в игре не проверено.\n" % (query, meta.get("iwd2r", "?")))
    if not keys:
        lf = os.path.join(d, "atlas_lua.db")
        hit = sqlite3.connect("file:%s?mode=ro" % lf.replace("\\", "/"), uri=True).execute("select name, file, line from lua_func where lower(name)=? order by file, line", (q.lower(),)).fetchall() if os.path.isfile(lf) else []
        if hit:
            print("Это не действие, триггер или опкод движка, а функция Lua из установки (IEex/EE):")
            for n, file, line in hit: print("- [F] `%s` %s:%d" % (n, file, line))
            print("\nКто её вызывает через опкод 500: effect %s. Что она делает, здесь не разобрано [?]." % hit[0][0])
            return
        print("Не найдено в IDS игры, IESDP (iwd2), ветках switch движка" + (" и функциях Lua." if os.path.isfile(lf) else "; функции Lua не проверялись (нет atlas_lua.db) [?].")); 
        if kind == "opcode" or (kind is None and q.isdigit()): print("Опкоды выше ванильных добавлены IEex/EE; их обработчики здесь не разобраны [?].")
        return
    if len(keys) > limit: print("Совпадений %d, показаны первые %d; уточните имя или префикс action:/trigger:/opcode:\n" % (len(keys), limit))
    for k, i in keys[:limit]:
        rows = c.execute("select name, dispatcher, disp_file, disp_line, handler, file, line, addr, verified, inline from entry where kind=? and id=?", (k, i)).fetchall()
        print("## %s %d%s %s" % (k, i, " (0x%X)" % i if k == "trigger" else "", rows[0][0] or "(без имени)"))
        if not rows[0][1]:
            print("- [?] ветки в switch нет: ID обрабатывается иначе (другая функция движка, IEex) или не используется\n"); continue
        for name, disp, dfile, dline, handler, hfile, hline, addr, ver, inline in rows:
            print("- [F] ветка `%s` %s:%d" % (disp, dfile, dline))
            where_ = "код прямо в ветке диспетчера" if inline else "обработчик `%s` %s:%d" % (handler, hfile, hline)
            print("  - %s; адрес %s; сверка iwd2r: %s%s" % (where_, "0x%X" % addr if addr else "?", ver, " (всего диспетчера, не этой ветки)" if inline else ""))
            if not inline:
                for x, lk, site, what, pr in c.execute("select addr, kind, lua_site, what, present from hook where func=? order by addr", (handler,)):
                    print("  - [F] IEex %s 0x%X %s%s: %s" % (lk, x, site, "" if pr else " (адреса нет в Lua установки)", what))
                if not c.execute("select 1 from hook where func=?", (handler,)).fetchone(): print("  - патчей внутри обработчика в site-triage нет")
        for disp in sorted({r[1] for r in rows}):
            H = c.execute("select addr, kind, lua_site, what, present from hook where func=? order by addr", (disp,)).fetchall()
            if H:
                print("- патчи самого диспетчера `%s` (%d, к этому ID могут не относиться):" % (disp, len(H)))
                fn = re.escape((rows[0][0] or "").split("(")[0])
                mine = [h for h in H if fn and re.search(r"\b%s\(" % fn, h[3], re.I)]
                if mine: print("  - [I] по описанию к этому ID относятся: " + ", ".join("0x%X" % h[0] for h in mine))
                for x, lk, site, what, pr in (mine + [h for h in H if h not in mine])[:8]: print("  - %s 0x%X %s%s: %s" % (lk, x, site, "" if pr else " (нет в установке)", what[:160]))
                if len(H) > 8: print("  - … ещё %d" % (len(H) - 8))
        print()
    print("## Не проверено\n- [?] патчи в функциях, которые обработчик вызывает дальше\n- [?] новые действия, триггеры и опкоды, которые IEex/EE определяют в Lua")
