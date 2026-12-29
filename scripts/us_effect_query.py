#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ctx.py effect: какие предметы и заклинания имеют эффект (номер опкода или функция Lua опкода 500)."""
import os, sqlite3
import us_ref_query

CAST = {146: "накладывает заклинание", 148: "накладывает в точку", 402: "добавляет эффекты из", 429: "при ударе по носителю", 430: "снаряд с эффектами из"}
TABLES = (("atlas_ext.db", "itm_effect", "itm"), ("atlas_spl.db", "spl_effect", "spl"))
# опкод 288 с p2=224: IWD2EE повторяет resource каждые p1*15 тиков (при флаге 0x100000 в save_type - каждые p1 тиков)
REPEAT_SRC = "override/IEex_IWD2_State.lua:12510,12520 (сверено на сборке 19.07.2026; так же в RedChimera/IWD2EE@60de546)"


def how(op, p1, p2, timing, dur, st):
    if op in CAST: return "опкод %d: %s" % (op, CAST[op])
    period = max(p1, 1) * (1 if st & 0x100000 else 15)
    n = ", за duration %d (%d тиков) - около %d раз" % (dur, dur * 15, dur * 15 // period) if timing == 0 and dur > 0 else ""
    return "опкод 288/224: повтор каждые %d тиков%s" % (period, n)


def healin(p1, p2, st):
    """MEHEALIN (IEex_IWD2_State.lua:4229): p1 = бонус (младшие 16 бит) | грани << 16 | число костей << 24."""
    bonus, sides, num = ((p1 & 0xFFFF) ^ 0x8000) - 0x8000, (p1 >> 16) & 0xFF, (p1 >> 24) & 0xFF
    bonus = {3: "мод.CHA*ур.паладина", 4: "мод.WIS*ур.монаха", 5: "2*ур.жреца"}.get(p2, bonus)   # мод. не меньше 1
    dice = "%dd%d" % (num, sides) if num and sides else ""
    text = "+".join(x for x in (dice, str(bonus) if bonus != 0 else "") if x) or "0"
    return text + ("; нежити - урон" if st & 0x1000000 else "")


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
    ref = us_ref_query.Ref(d)
    print("# Ресурсы с эффектом: %s\n[F] поля эффектов ITM/SPL из игры; что делает функция Lua, здесь не разобрано [?]\n" % ", ".join(k + ref.tag(int(k)) if k.isdigit() else k for k in keys))
    for k in keys:
        if k.isdigit() and ref.op_mark(int(k)): print("Пометка у опкода %s - по коду движка, в игре не проверено [F код]; подробнее: ctx.py ref op:%s\n" % (k, k))
    spells = []
    for db, table, names in TABLES:
        f = os.path.join(d, db)
        if not os.path.isfile(f): print("- [?] не проверено: нет " + db); continue
        c = sqlite3.connect("file:%s?mode=ro" % f.replace("\\", "/"), uri=True)
        where, args = [], []
        for k in keys:
            if k.isdigit(): where.append("opcode=?"); args.append(int(k))
            else: where.append("(opcode=500 and upper(resource)=?)"); args.append(k.upper())
        rows = c.execute("select e.resref, n.name, e.opcode, e.p1, e.p2, e.duration, e.dice_thrown, e.dice_sides, e.resource, e.save_type from %s e left join %s n on n.resref=e.resref where %s order by e.resref, e.opcode"
                         % (table, names, " or ".join(where).replace("opcode", "e.opcode").replace("resource", "e.resource")), args).fetchall()
        rows = list(dict.fromkeys(rows))
        if names == "spl": spells = sorted({r[0].upper() for r in rows})
        print("## %s: ресурсов %d, эффектов %d" % (names.upper(), len({r[0] for r in rows}), len(rows)))
        mh = any(x[2] == 500 and (x[8] or "").upper() == "MEHEALIN" for x in rows)
        if rows: print("| resref | имя | опкод | p1 | p2 | duration | кости | resource |%s\n|---|---|---|---|---|---|---|---|%s" % ((" MEHEALIN: HP |", "---|") if mh else ("", "")))
        for r, n, op, p1, p2, dur, dt, ds, res, st in rows[:limit]:
            line = "| %s | %s | %d%s | %d | %d | %d | %s | %s |" % (r, n or "", op, ref.tag(op), p1, p2, dur, "%dd%d" % (dt, ds) if dt or ds else "", res or "")
            if mh: line += " %s |" % (healin(p1, p2, st) if op == 500 and (res or "").upper() == "MEHEALIN" else "")
            print(line)
        if len(rows) > limit: print("… ещё %d (увеличьте --n)" % (len(rows) - limit))
        print()
    if any(k.upper() == "MEHEALIN" for k in keys):
        print("[F код] MEHEALIN: override/IEex_IWD2_State.lua:4229. Сверху действуют модификаторы лечащего (опкод 288 с p2=191 - добавка и множитель, 238 - максимум, усиление x1.5); здесь они не посчитаны [?]\n")
    inv = invokers(d, spells)
    print("## Через вызов найденных заклинаний: ресурсов %d" % len(inv))
    if inv:
        print("| тип | resref | имя | цепочка | как |\n|---|---|---|---|---|")
        out = [(k, r, n, ch, h) for (k, r), (n, ways) in sorted(inv.items()) for ch, h in ways]
        for k, r, n, ch, h in out[:limit]: print("| %s | %s | %s | %s | %s |" % (k, r, n, ch, h))
        if len(out) > limit: print("… ещё %d строк (увеличьте --n)" % (len(out) - limit))
        if any("288/224" in x[4] for x in out):
            print("\n[F код] повтор 288/224: %s. Число повторов - расчёт [I]; в игре подтверждено только на 00POTN26 (10 раз по 5 HP, 26.12) [V]" % REPEAT_SRC)
    print("Не прослежено: EFF-файлы, вызовы из функций Lua (опкод 500) и из скриптов [?]; вложенность не глубже 3.")
