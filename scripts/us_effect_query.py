#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ctx.py effect: какие предметы и заклинания имеют эффект (номер опкода или функция Lua опкода 500)."""
import os, sqlite3

CAST = {146: "накладывает заклинание", 148: "накладывает в точку", 402: "добавляет эффекты из", 429: "при ударе по носителю", 430: "снаряд с эффектами из"}
TABLES = (("atlas_ext.db", "itm_effect", "itm"), ("atlas_spl.db", "spl_effect", "spl"))
# опкод 288 с p2=224: IWD2EE повторяет resource каждые p1*15 тиков (при флаге 0x100000 в save_type - каждые p1 тиков)
REPEAT_SRC = "override/IEex_IWD2_State.lua:12510,12520 (сверено на сборке 19.07.2026; так же в RedChimera/IWD2EE@60de546)"


def how(op, p1, p2, timing, dur, st):
    if op in CAST: return "опкод %d: %s" % (op, CAST[op])
    period = max(p1, 1) * (1 if st & 0x100000 else 15)
    n = " , за duration %d с - около %d раз" % (dur, dur * 15 // period) if timing == 0 and dur > 0 else ""
    return "опкод 288/224: повтор каждые %d тиков%s" % (period, n.replace(" ,", ","))


def invokers(d, spells, depth=3):
    """Кто вызывает найденные заклинания: {(тип, resref): (имя, цепочка, способ)}."""
    links = {}
    for db, table, kind in TABLES:
        f = os.path.join(d, db)
        if not os.path.isfile(f): continue
        c = sqlite3.connect("file:%s?mode=ro" % f.replace("\\", "/"), uri=True)
        for r, n, res, op, p1, p2, tm, dur, st in c.execute(
                "select e.resref, n.name, upper(e.resource), e.opcode, e.p1, e.p2, e.timing, e.duration, e.save_type from %s e left join %s n on n.resref=e.resref "
                "where e.resource<>'' and (e.opcode in (%s) or (e.opcode=288 and e.p2=224)) order by e.resref" % (table, kind, ",".join(map(str, CAST)))):
            links.setdefault(res, []).append((kind, r, n or "", how(op, p1, p2, tm, dur, st)))
    found, front = {}, {s: s for s in spells}
    for _ in range(depth):
        nxt = {}
        for child, chain in front.items():
            for kind, r, n, h in links.get(child.upper(), []):
                key = (kind, r.upper())
                if r.upper() in chain.split(" -> "): continue
                ways = found.setdefault(key, (n, []))[1]
                if (chain, h) not in ways: ways.append((chain, h))
                if kind == "spl": nxt[r.upper()] = "%s -> %s" % (r.upper(), chain)
        front = nxt
    return found


def show(d, keys, limit=100):
    print("# Ресурсы с эффектом: %s\n[F] поля эффектов ITM/SPL из игры; что делает функция Lua, здесь не разобрано [?]\n" % ", ".join(keys))
    spells = []
    for db, table, names in TABLES:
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
        if names == "spl": spells = sorted({r[0].upper() for r in rows})
        print("## %s: ресурсов %d, эффектов %d" % (names.upper(), len({r[0] for r in rows}), len(rows)))
        if rows: print("| resref | имя | опкод | p1 | p2 | duration | кости | resource |\n|---|---|---|---|---|---|---|---|")
        for r, n, op, p1, p2, dur, dt, ds, res in rows[:limit]:
            print("| %s | %s | %d | %d | %d | %d | %s | %s |" % (r, n or "", op, p1, p2, dur, "%dd%d" % (dt, ds) if dt or ds else "", res or ""))
        if len(rows) > limit: print("… ещё %d (увеличьте --n)" % (len(rows) - limit))
        print()
    inv = invokers(d, spells)
    print("## Через вызов найденных заклинаний: ресурсов %d" % len(inv))
    if inv:
        print("| тип | resref | имя | цепочка | как |\n|---|---|---|---|---|")
        out = [(k, r, n, ch, h) for (k, r), (n, ways) in sorted(inv.items()) for ch, h in ways]
        for k, r, n, ch, h in out[:limit]: print("| %s | %s | %s | %s | %s |" % (k, r, n, ch, h))
        if len(out) > limit: print("… ещё %d строк (увеличьте --n)" % (len(out) - limit))
        if any("288/224" in x[4] for x in out):
            print("\n[F код] повтор 288/224: %s. Расчёт числа повторов - вывод [I], в игре не проверено [?]" % REPEAT_SRC)
    print("Не прослежено: EFF-файлы, вызовы из функций Lua (опкод 500) и из скриптов [?]; вложенность не глубже 3.")
