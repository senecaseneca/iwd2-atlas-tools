#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ctx.py forest --area ARxxxx [--cre RESREF]: что менять, чтобы добавить существо в область, и что это затронет."""
import collections


def show(db, area, cre, xp, mode):
    A, C = area.upper(), cre.upper()
    q = lambda s, *p: db.execute(s, p).fetchall()
    f = q("select layer, script, n_actors from r.are_file where upper(res)=?", A)
    if not f: print("СТОП: области %s нет в atlas_are.db" % A); return
    layer, script, n = f[0]
    how = ""
    if not script and q("select 1 from k.bcs_script where res=?", A):   # пустое поле ARE: движок берёт BCS с именем области
        script, how = A, " (поле в ARE пустое: берётся по имени области [I, код iwd2r и GemRB])"
    sl = q("select layer from k.bcs_script where res=?", (script or "").upper())
    print("# Добавить существо в %s\n" % A)
    print("[F] %s.ARE: слой %s, актёров %d. Скрипт области `%s`%s: %s. Кто менял файл: versions %s\n" % (A, layer, n, script, how, "слой " + sl[0][0] if sl else "не найден [?]", A))

    act = q("select name, cre, x, y, diff from r.are_actor where upper(area)=? order by name", A)
    lvl2, lvl3 = q("select lvl2, lvl3 from r.are_file where upper(res)=?", A)[0]
    ea = {r[0]: (r[1], r[2], r[3]) for r in q("select upper(resref), ea, cr, hp from cre")}
    hostile = [x for x in act if ea.get(x[1].upper(), (0, 0, 0))[0] > 200 and ea[x[1].upper()][2] < 900]   # HP 900+ - служебные существа, как в forest
    # ступени среднего уровня партии (iwd2r CGameArea::Unmarshal): ниже lvl3 - маска 1 или 2 (с lvl2), с lvl3 - маска 4
    tiers = [(m, t) for m, t, ok in ((1, "ниже %d" % lvl2, lvl2 > 1 and lvl3 > 1), (2, "%d-%d" % (max(lvl2, 1), lvl3 - 1), lvl3 > max(lvl2, 1)), (4, "от %d" % max(lvl3, 1), True)) if ok]
    print("## Враги в записях области [F]: %d" % len(hostile))
    if hostile: print("| актёр | CRE | CR | HP | x, y | при среднем уровне отряда |\n|---|---|---|---|---|---|")
    for nm, c, x, y, mask in hostile:
        on = [t for m, t in tiers if mask & m]
        print("| %s | %s | %d | %d | %d, %d | %s |" % (nm, c.upper(), ea[c.upper()][1], ea[c.upper()][2], x, y, "любой" if len(on) == len(tiers) else ", ".join(on) or "никогда"))
    if hostile:
        print("\nПоявляется врагов [I, по коду iwd2r; OverrideAreaDifficulty может изменить ступень]: " + "; ".join("уровень %s - %d" % (t, sum(1 for h in hostile if h[4] & m)) for m, t in tiers))
        print("Существо из CreateCreature() от уровня отряда не зависит [I].")

    nsp = q("select count(*) from r.are_spawn where upper(area)=?", A)[0][0]
    nrest = q("select count(*) from r.are_rest_cre where upper(area)=?", A)[0][0]
    print("\n## Что менять (выбрать один способ)\n| Способ | Сейчас в области | Что менять | Метка |\n|---|---|---|---|")
    print("| постоянный актёр | актёров %d | запись актёра в %s.ARE (WeiDU) | [I] |" % (n, A))
    print("| по условию квеста | %s | блок CreateCreature() в `%s` (WeiDU, расширение скрипта) | [I] |" % ("скрипт есть" if sl else "скрипта нет", script))
    print("| точка появления | точек %d | %s | [I] |" % (nsp, "изменить список существ точки" if nsp else "создать точку в ARE"))
    print("| встреча при отдыхе | существ в таблице %d | %s | [I] |" % (nrest, "изменить таблицу отдыха ARE" if nrest else "заполнить таблицу отдыха ARE"))
    print("Уже посещённая область берётся из сохранения: правка ARE в нём не появится [I, не проверено в игре].")

    # блоки скрипта области, которые называют актёров по именам
    names = {x[0].upper(): x[0] for x in act if x[0]}
    blocks = collections.defaultdict(lambda: [set(), set(), set()])   # имена, действия/триггеры, переменные
    for table, objs in (("bcs_cond", "obj"), ("bcs_act", "o0||'|'||o1||'|'||o2")):
        for blk, fn, o, s1, s2 in q("select blk, fn, %s, s1, s2 from k.%s where res=?" % (objs, table), (script or "").upper()):
            hit = {names[k] for v in (o or "", s1 or "", s2 or "") for k in names if '"%s"' % k in v.upper() or v.upper() == k}
            if hit: blocks[blk][0].update(hit); blocks[blk][1].add(fn)
    for blk, fn, s1, s2 in q("select blk, fn, s1, s2 from k.bcs_cond where res=? union all select blk, fn, s1, s2 from k.bcs_act where res=?", (script or "").upper(), (script or "").upper()):
        if blk in blocks and fn in ("Global", "GlobalGT", "GlobalLT", "SetGlobal"):
            blocks[blk][2].add((s1 or "")[:6] + ":" + (s1 or "")[6:] if not s2 else s2 + ":" + s1)
    print("\n## Что затронет\n### Скрипт области называет актёров по именам: блоков %d [F]" % len(blocks))
    if blocks:
        print("Новое существо в эти списки само не попадёт: решить, добавлять ли его в блок.\n| блок | имена | функции | переменные блока |\n|---|---|---|---|")
        for b, (nm, fn, v) in sorted(blocks.items()):
            nm = sorted(nm)
            print("| %d | %s%s | %s | %s |" % (b, ", ".join(nm[:6]), " и ещё %d" % (len(nm) - 6) if len(nm) > 6 else "", ", ".join(sorted(fn)), ", ".join(sorted(v))))
        print("Текст блоков: script %s" % script)

    if C:
        i = q("select c.cr, c.hp, c.ea, coalesce(n.name,'') from cre c left join e.cre_name n on upper(n.resref)=upper(c.resref) where upper(c.resref)=?", C)
        print("\n### Существо %s" % C)
        if not i: print("- в atlas_cre.db нет [F]: нужен новый CRE"); return
        cr, hp, side, nm = i[0]
        print("- [F] %s: CR %d, HP %d, EA %d%s. XP за него: %d (%s) [I]" % (nm, cr, hp, side, "" if side > 200 else " - не враг", xp(cr), mode))
        used = q("select upper(area), count(*) from r.are_actor where upper(cre)=? group by 1 order by 1", C)
        print("- [F] уже стоит актёром: %s" % (", ".join("%s x%d" % u for u in used) or "нигде"))
        dv = q("select death1 from cre_var where upper(resref)=?", C)
        if dv and dv[0][0]:
            readers = q("select distinct res from k.bcs_ref where name=?", dv[0][0]) if q("select 1 from pragma_table_info('bcs_ref','k') where name='name'") else []
            print("- [F] при смерти растёт переменная `%s`%s. Полный список читающих: var %s" % (dv[0][0], ": читают " + ", ".join(r[0] for r in readers) if readers else "", dv[0][0]))
        sc = q("select slot, script from cre_script where upper(resref)=? and script<>''", C)
        print("- [F] скрипты в CRE: %s; актёр в ARE может назначить свои" % (", ".join("%s=%s" % x for x in sc) or "нет"))
        if not q("select 1 from r.sqlite_master where name='are_script'"): print("- [?] скрипты актёров не прочитаны: нет are_script (rebuild_all.py --only are)")
        else:
            own = q("select slot, upper(script), count(*) from r.are_script where upper(cre)=? and upper(area)=? and src in ('actor','embedded') and script<>'' group by 1, 2 order by 1, 2", C, area.upper())
            where = "в этой области"
            if not own:
                own = q("select slot, upper(script), count(*) from r.are_script where upper(cre)=? and src in ('actor','embedded') and script<>'' group by 1, 2 order by 1, 2", C)
                where = "в других областях"
            if own:
                print("- [F] скрипты, назначенные записями актёров %s: %s" % (where, ", ".join("%s=%s (x%d)" % x for x in own)))
                print("- [I] существо из CreateCreature() этих скриптов не получит: назначить их в копии CRE или действием ChangeAIScript")
    print("\nНе проверено [?]: диалоги и скрипты других областей, считающие существ; проходимость точки; проверка в игре.")
