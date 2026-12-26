#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ctx.py effect: какие предметы и заклинания имеют эффект (номер опкода или функция Lua опкода 500)."""
import os, sqlite3


def show(d, keys, limit=100):
    print("# Ресурсы с эффектом: %s\n[F] поля эффектов ITM/SPL из игры; что делает функция Lua, здесь не разобрано [?]\n" % ", ".join(keys))
    for db, table, names in (("atlas_ext.db", "itm_effect", "itm"), ("atlas_spl.db", "spl_effect", "spl")):
        f = os.path.join(d, db)
        if not os.path.isfile(f): print("- [?] не проверено: нет " + db); continue
        c = sqlite3.connect("file:%s?mode=ro" % f.replace("\\", "/"), uri=True)
        where, args = [], []
        for k in keys:
            if k.isdigit(): where.append("opcode=?"); args.append(int(k))
            else: where.append("(opcode=500 and upper(resource)=?)"); args.append(k.upper())
        rows = c.execute("select e.resref, n.name, e.opcode, e.p1, e.p2, e.duration, e.dice_thrown, e.dice_sides, e.resource from %s e left join %s n on n.resref=e.resref where %s order by e.resref, e.opcode"
                         % (table, names, " or ".join(where).replace("opcode", "e.opcode").replace("resource", "e.resource")), args).fetchall()
        rows = list(dict.fromkeys(rows))
        print("## %s: ресурсов %d, эффектов %d" % (names.upper(), len({r[0] for r in rows}), len(rows)))
        if rows: print("| resref | имя | опкод | p1 | p2 | duration | кости | resource |\n|---|---|---|---|---|---|---|---|")
        for r, n, op, p1, p2, dur, dt, ds, res in rows[:limit]:
            print("| %s | %s | %d | %d | %d | %d | %s | %s |" % (r, n or "", op, p1, p2, dur, "%dd%d" % (dt, ds) if dt or ds else "", res or ""))
        if len(rows) > limit: print("… ещё %d (увеличьте --n)" % (len(rows) - limit))
        print()
