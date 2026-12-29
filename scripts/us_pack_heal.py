#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ctx.py pack heal: зелья, которые лечат, - сколько, где взять, кто забирает и пьёт, как сделать своё. Одной командой из баз."""
import os, re, sqlite3
import us_gaps, us_effect_query as FX, us_ref_query

POTION = 9                       # ITM item_type
INVOKE = (146, 148, 402)         # опкоды, исполняющие заклинание из resource
NEED = ("atlas_ext.db", "atlas_spl.db", "atlas_edges.db", "atlas_dlg.db", "atlas_bcs.db")
COLS = "upper(resref), opcode, p1, p2, timing, duration, dice_thrown, dice_sides, upper(resource), save_type"


def ro(d, n):
    f = os.path.join(d, n)
    if not os.path.isfile(f): raise SystemExit("СТОП: нет %s" % f)
    return sqlite3.connect("file:%s?mode=ro" % f.replace("\\", "/"), uri=True)


def effects(c, table):
    out = {}
    for r in c.execute("select %s from %s order by resref, grp, ab, seq" % (COLS, table)): out.setdefault(r[0], []).append(r[1:])
    return out


def amount(p1, dt, ds):
    dice = "%dd%d" % (dt, ds) if dt > 0 and ds > 0 else ""
    return "+".join(x for x in (dice, str(p1) if p1 else "") if x) or "0"


def heal_of(rows, spl, seen=()):
    """Список описаний лечения для набора эффектов (с заходом в вызываемые заклинания, не глубже 3)."""
    out = []
    for op, p1, p2, tm, dur, dt, ds, res, st in rows:
        if op == 17:
            v = amount(p1, dt, ds)
            out.append("HP = %s" % v if p2 == 1 else "%s%% HP" % v if p2 == 2 else v)
        elif op == 18: out.append("макс. HP +%s (duration %d)" % (amount(p1, dt, ds), dur))
        elif op == 98: out.append("регенерация: опкод 98, p1=%d, режим %d, duration %d" % (p1, p2, dur))
        elif op == 500 and res == "MEHEALIN": out.append(FX.healin(p1, p2, st))
        elif (op in INVOKE or (op == 288 and p2 == 224)) and res in spl and res not in seen and len(seen) < 3:
            sub = heal_of(spl[res], spl, seen + (res,))
            if not sub: continue
            if op != 288: out += sub; continue
            period = max(p1, 1) * (1 if st & 0x100000 else 15)
            n = dur * 15 // period if tm == 0 and dur > 0 else 0
            total = " = %d" % (int(sub[0]) * n) if n and len(sub) == 1 and sub[0].isdigit() else ""
            out.append("%s каждые %d тиков%s%s [%s]" % (" и ".join(sub), period, " × %d" % n if n else "", total, res))
    return list(dict.fromkeys(out))


def ops_of(rows, spl, seen=()):
    """Все опкоды набора эффектов с заходом в вызываемые заклинания (как в heal_of)."""
    out = set()
    for op, p1, p2, tm, dur, dt, ds, res, st in rows:
        out.add(op)
        if (op in INVOKE or (op == 288 and p2 == 224)) and res in spl and res not in seen and len(seen) < 3:
            out |= ops_of(spl[res], spl, seen + (res,))
    return out


def alchemy(dlg):
    """USALCP01: состояние с порогом Алхимии -> открываемый магазин. {магазин: минимальное значение навыка}"""
    out = {}
    for st, trig in dlg.execute("select st, trig from dlg_state where res='USALCP01'"):
        m = re.search(r"CheckSkillGT\(Player1,(\d+),Alchemy\)", trig or "")
        for (act,) in dlg.execute("select act from dlg_trans where res='USALCP01' and st=?", (st,)):
            for s in re.findall(r'StartStore\("(\w+)"', act or ""):
                v = int(m.group(1)) + 1 if m else 0
                out[s.upper()] = min(v, out.get(s.upper(), v))
    return out


def short(items, n=8):
    items = sorted(items)
    return ", ".join(items[:n]) + (" и ещё %d" % (len(items) - n) if len(items) > n else "")


def show(d):
    ext, sp, edge, dlg, bcs = [ro(d, n) for n in NEED]
    itm = effects(ext, "itm_effect"); spl = effects(sp, "spl_effect")
    info = {r[0]: r[1:] for r in ext.execute("select upper(resref), coalesce(name,''), item_type, price from itm")}
    stores = {r[0]: r[1] or "" for r in ext.execute("select upper(resref), name from sto")}
    heals = {r: h for r, rows in itm.items() for h in [heal_of(rows, spl)] if h and r in info}
    potions = sorted((r for r in heals if info[r][1] == POTION), key=lambda r: (info[r][0], info[r][2], r))
    others = sorted(r for r in heals if info[r][1] != POTION)
    skill = alchemy(dlg)
    # Магазин, который никто не открывает StartStore. Сумки (одноимённый предмет) открываются через предмет и не помечаются.
    opened = {r[0][4:].upper() for r in edge.execute("select distinct dst from edge where role='opens_store'")}
    mark = lambda s: s if s in opened or s in info else s + "*"

    data = {}
    for p in potions:
        src, keys = us_gaps.item_sources(edge, "itm:" + p)
        sto = {s[4:] for role, s, _ in src if role == "sells"}
        alc = [skill[s] for s in sto if s in skill]
        data[p] = dict(
            shops={s for s in sto if not s.startswith("USALCP")}, alc=min(alc) if alc else None,
            alc_closed=bool(sto) and not alc and any(s.startswith("USALCP") for s in sto),
            boxes=us_gaps.container_counts(d, sorted({p} | {k[3:] for k in keys})) if any(r == "contains" for r, _, _ in src) else None,
            gives={s.split(":", 1)[1] for role, s, _ in src if role == "gives"},
            npc={s for role, s, _ in src if role == "has_item"},
            keys={k[3:] for k in keys}, any=bool(src))
    found = [p for p in potions if data[p]["any"]]
    lost = [p for p in potions if not data[p]["any"]]

    ref = us_ref_query.Ref(d)
    print("# Пакет «лечебные зелья» (собран из баз)\n")
    print("Метки: [F] поле файла игры, [I] вывод, [V] проверено в игре, [?] неизвестно. «Лечит» определено по опкодам %s, функции MEHEALIN и по заклинаниям, которые зелье вызывает; другие функции Lua не разбирались [?].\n" % ", ".join("%d%s" % (n, ref.tag(n)) for n in (17, 18, 98)))
    print("Зелий с лечением: %d, из них с найденным источником: %d. Прочих предметов с лечением: %d.\n" % (len(potions), len(found), len(others)))

    print("## 1. Зелья: сколько лечат [F поля; итог повторов - расчёт I]\n| ITM | название | лечение | цена | ключ RT |\n|---|---|---|---|---|")
    for p in found: print("| %s | %s | %s | %d | %s |" % (p, info[p][0], "; ".join(heals[p]), info[p][2], ", ".join(sorted(data[p]["keys"]))))
    if ref.db:
        used = {}
        for p in found:
            for op in ops_of(itm[p], spl): used[op] = used.get(op, 0) + 1
        print("\nИз каких эффектов состоят эти зелья и вызываемые ими заклинания (опкод, в скольких зельях) [F поля; названия и пометки: ctx.py ref]: "
              + "; ".join("%d%s - %d" % (op, ref.tag(op), n) for op, n in sorted(used.items())) + ".")

    print("\n## 2. Где взять [F]")
    for (k,) in edge.execute("select name from source where status='missing' order by 1"):
        print("[?] источник не прочитан: `%s`%s" % (k, " - колонка контейнеров пуста не потому, что в них ничего нет" if k == "atlas_are.are_item" else ""))
    print("| ITM | магазины | контейнеры ARE: областей / записей / сумма q1 | алхимия, мин. навык | выдают (диалог, скрипт) | CRE с предметом |\n|---|---|---|---|---|---|")
    for p in found:
        x = data[p]
        boxes = "%d / %d / %d" % x["boxes"][:3] if x["boxes"] and x["boxes"][1] else ""
        alc = str(x["alc"]) if x["alc"] is not None else "только в магазине, который USALCP01 не открывает" if x["alc_closed"] else ""
        print("| %s | %s | %s | %s | %s | %s |" % (p, short(map(mark, x["shops"]), 12), boxes, alc, short(x["gives"], 6), len(x["npc"]) or ""))
    print("\nМагазины: " + "; ".join("%s %s" % (mark(s), stores.get(s, "")) for s in sorted({s for p in found for s in data[p]["shops"]})))
    if any(mark(s) != s for p in found for s in data[p]["shops"]):
        print("`*` - в разобранных диалогах и скриптах этот магазин никто не открывает (StartStore); Lua и движок не проверялись [?]. Местом покупки его не считать без проверки.")
    print("Ключ RT в магазине или контейнере: обычная игра и Heart of Fury дают разные предметы [F таблицы; подмена движком в игре не проверена].")
    if lost: print("\nБез найденного источника (%d): %s. Не проверялись выдача из Lua и создание движком [?]" % (len(lost), ", ".join(lost)))

    targets = {"itm:" + p for p in potions} | {"rt:" + k for p in found for k in data[p]["keys"]}
    marks = ",".join("?" * len(targets))
    takes = {}
    for src, dst in edge.execute("select distinct src, dst from edge where role='takes' and dst in (%s)" % marks, sorted(targets)): takes.setdefault(src, set()).add(dst.split(":", 1)[1])
    print("\n## 3. Кто забирает зелья (квесты затронет замена предмета) [F]\n| откуда | что |\n|---|---|")
    for s in sorted(takes): print("| %s | %s |" % (s, short(takes[s])))
    if not takes: print("| в разобранных источниках нет | |")

    print("\n## 4. ИИ: при каком HP пьют [F текст скрипта; пьют ли в игре - ?]\n| ITM | порог HPPercentLT | скриптов | CRE с такими скриптами |\n|---|---|---|---|")
    for p in potions:
        blocks = bcs.execute("select distinct res, blk from bcs_cond where fn='HasItem' and upper(s1)=? and neg=0", (p,)).fetchall()
        th, scripts = set(), set()
        for res, blk in blocks:
            if not bcs.execute("select 1 from bcs_act where res=? and blk=? and fn='UseItem' and upper(s1)=?", (res, blk, p)).fetchone(): continue
            scripts.add(res)
            th |= {r[0] for r in bcs.execute("select p1 from bcs_cond where res=? and blk=? and fn='HPPercentLT' and neg=0", (res, blk))}
        if not scripts: continue
        cre = set()
        for s in scripts: cre |= {r[0] for r in edge.execute("select src from edge where dst=? and role='runs' and src like 'cre:%'", ("script:" + s.upper(),))}
        print("| %s | %s | %d | %d |" % (p, ", ".join(map(str, sorted(th))) or "без порога в блоке", len(scripts), len(cre)))

    rep = sorted(r for r, rows in itm.items() if r in info and any(x[0] == 288 and x[2] == 224 and x[7] in spl and heal_of(spl[x[7]], spl) for x in rows))
    print("\n## 5. Постепенное лечение: образцы (опкод 288, p2=224) [F]\n| ITM | название | тип | лечение |\n|---|---|---|---|")
    for r in rep[:25]: print("| %s | %s | %s | %s |" % (r, info[r][0], "зелье" if info[r][1] == POTION else info[r][1], "; ".join(heals[r])))
    if len(rep) > 25: print("… ещё %d: ctx.py effect 17" % (len(rep) - 25))
    print("\nПрочие предметы с лечением (%d): %s" % (len(others), ", ".join(others)))

    notes = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notes_heal.md")
    print("\n" + (open(notes, encoding="utf-8").read().rstrip() if os.path.isfile(notes) else "[?] нет notes_heal.md: правила движка не добавлены"))
