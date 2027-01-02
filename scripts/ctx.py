#!/usr/bin/env python3
# ctx.py: единая точка входа Atlas. Подключает базы ТОЛЬКО на чтение, строит временные представления, выдаёт пакеты контекста.
#   py ctx.py --dir C:\Games\IWD2_Atlas_Tools boss AR6050 --cr 22 [--ref 60GUARDI]
#   py ctx.py --dir ... pack heal                                  # сценарий «лечебное зелье»
#   py ctx.py --dir ... pack forest [--area ARxxxx --cre RESREF]   # сценарий «монстр в лес»
#   py ctx.py --dir ... xp [ARxxxx]            # опыт и уровень героя: отряд из шести и соло
#   py ctx.py --dir ... econ [ПРЕДМЕТ|МАГАЗИН] # цены, где купить и найти, золото отряда по частям игры; --in МАГАЗИН --price N
#   py ctx.py --dir ... feat [номер|имя|new]    # черты: список, карточка (требования, кому выдаётся, эффект, кого затронет), новая черта
#   py ctx.py --dir ... ref [номер|0x..|имя]   # эффекты, триггеры, действия: названия, «не работает», скрытые
#   py ctx.py --dir ... sql "select ..."       # произвольный запрос
# Файлы в --dir: atlas_cre.db, atlas_ext.db, atlas_spl.db и разборы atlas_{bif,are,bcs,dlg,2da,ids,lua}.db. atlas.db и atlas_links.db (legacy) не нужны.
import argparse, os, sqlite3, sys, types, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import atlas_build as B

ap = argparse.ArgumentParser(); ap.add_argument("--dir", default="."); ap.add_argument("--out", default=""); ap.add_argument("--normal", action="store_true")  # XP: по умолчанию HoF (CR+10), --normal = обычная сложность  # --out: писать файл сразу в UTF-8 (в PowerShell перенаправление портит кодировку)
sp = ap.add_subparsers(dest="cmd", required=True)
p = sp.add_parser("boss"); p.add_argument("area"); p.add_argument("--cr", type=int, required=True); p.add_argument("--ref", default="")
p = sp.add_parser("forest"); p.add_argument("--cr", type=int, default=0); p.add_argument("--area", default=""); p.add_argument("--cre", default="")
p = sp.add_parser("pack"); p.add_argument("scenario", choices=("heal", "forest")); p.add_argument("--area", default=""); p.add_argument("--cre", default=""); p.add_argument("--cr", type=int, default=0)  # сценарии приёмки одной командой
p = sp.add_parser("refs"); p.add_argument("resref")
p = sp.add_parser("edges"); p.add_argument("resref"); p.add_argument("--n", type=int, default=40)
p = sp.add_parser("gaps"); p.add_argument("resref", nargs="+")
p = sp.add_parser("engine"); p.add_argument("query"); p.add_argument("--n", type=int, default=15)
p = sp.add_parser("versions"); p.add_argument("resref", nargs="+")
p = sp.add_parser("effect"); p.add_argument("keys", nargs="+"); p.add_argument("--n", type=int, default=100)
p = sp.add_parser("ref"); p.add_argument("keys", nargs="*"); p.add_argument("--n", type=int, default=1500)  # справочник: эффекты, триггеры, действия
p = sp.add_parser("dangling")
p = sp.add_parser("golden")  # контрольные вопросы приёмки
p = sp.add_parser("xp"); p.add_argument("area", nargs="?", default=""); p.add_argument("--party", type=int, default=6)  # опыт и уровень по областям
p = sp.add_parser("econ"); p.add_argument("key", nargs="?", default=""); p.add_argument("--in", dest="store", default=""); p.add_argument("--price", type=int); p.add_argument("--type", type=int, dest="itype")  # экономика
p.add_argument("--cha", type=int, default=10); p.add_argument("--rep", type=int, default=10); p.add_argument("--merc", action="store_true"); p.add_argument("--party", type=int, default=6)
p = sp.add_parser("feat"); p.add_argument("key", nargs="*")  # черты
p = sp.add_parser("check"); p.add_argument("--save", action="store_true"); p.add_argument("--force", action="store_true"); p.add_argument("--n", type=int, default=40)
p = sp.add_parser("manifest"); p.add_argument("--part", choices=("all", "summary", "components", "tables"), default="all")
p = sp.add_parser("get"); p.add_argument("resref")
p = sp.add_parser("similar"); p.add_argument("resref"); p.add_argument("--n", type=int, default=15)
p = sp.add_parser("uses"); p.add_argument("resref")
p = sp.add_parser("impact"); p.add_argument("resref")
p = sp.add_parser("var"); p.add_argument("name")
p = sp.add_parser("script"); p.add_argument("resref")
p = sp.add_parser("lua"); p.add_argument("name"); p.add_argument("--n", type=int, default=20)
p = sp.add_parser("chain"); p.add_argument("resref"); p.add_argument("--n", type=int, default=6)
p = sp.add_parser("sql"); p.add_argument("query"); p.add_argument("--limit", type=int, default=0)
p = sp.add_parser("schema"); p.add_argument("table", nargs="?", default="")
p = sp.add_parser("search"); p.add_argument("text"); p.add_argument("--kind", default=""); p.add_argument("--n", type=int, default=20)
a = ap.parse_args()
if a.normal: B.XP_OFF = 0
if a.out: sys.stdout = open(a.out, "w", encoding="utf-8")

def path(n, must=True):
    f = os.path.join(a.dir, n)
    if must and not os.path.isfile(f): sys.exit(f"СТОП: нет {f}")
    return f

if a.cmd == "golden":
    import us_golden
    us_golden.show(a.dir)
    sys.exit(0)
if a.cmd == "pack":
    if a.scenario == "heal":
        import us_pack_heal
        us_pack_heal.show(a.dir)
        sys.exit(0)
    a.cmd = "forest"
if a.cmd == "xp":
    import us_xp
    us_xp.show(a.dir, a.area, a.party)
    sys.exit(0)
if a.cmd == "econ":
    import us_econ
    us_econ.show(a.dir, a.key, a.store, a.price, a.itype, a.cha, a.rep, a.merc, a.party)
    sys.exit(0)
if a.cmd == "feat":
    import us_feat
    us_feat.show(a.dir, " ".join(a.key))
    sys.exit(0)
if a.cmd == "check":
    import us_check
    us_check.show(a.dir, a.save, a.force, a.n)
    sys.exit(0)
if a.cmd == "versions":  # только atlas_inv.db
    c = sqlite3.connect("file:%s?mode=ro" % path("atlas_inv.db").replace("\\", "/"), uri=True)
    for n in a.resref:
        rows = c.execute("select type, layer, size, sha1, src from instance where resref=? order by type, layer", (n.split(".")[0].upper(),)).fetchall()
        print("## %s" % n.upper())
        if not rows: print("- не найдено в BIF и override среди типов данных [F]"); continue
        for t, lay, size, h, src in rows: print("- %s %s: %s байт, sha1 %s, %s" % (t, lay, size, (h or "?")[:12], src))
        if c.execute("select 1 from sqlite_master where name='backup'").fetchone():
            B = c.execute("select type, mod, comp, size, sha1, path from backup where resref=? order by type, mod, comp", (n.split(".")[0].upper(),)).fetchall()
            for t, mod, comp, size, h, p_ in B: print("- [F] %s менял компонент WeiDU %s #%s; копия до него: %s байт, sha1 %s, %s" % (t, mod, comp, size, h[:12], p_))
            have = [r[0] for r in c.execute("select distinct type from instance where resref=? and layer='override' order by type", (n.split(".")[0].upper(),))]
            for t in have:
                if t not in {r[0] for r in B}: print("- %s: копии WeiDU нет; если файл отличается от BIF, кто изменил, неизвестно [?]" % t)
        for t, act, vs in c.execute("select type, active, vs_bif from resource where resref=?", (n.split(".")[0].upper(),)):
            print("- %s: действует %s [I]%s" % (t, act, {"same": ", копия совпадает с BIF [F]", "differs": ", копия отличается от BIF [F]", "?": ", копия в BIF не прочитана [?]"}.get(vs, "")))
    sys.exit(0)
if a.cmd == "effect":
    import us_effect_query
    us_effect_query.show(a.dir, a.keys, a.n)
    sys.exit(0)
if a.cmd == "ref":  # atlas_ref.db; счётчики использования берутся из остальных баз
    import us_ref_query
    us_ref_query.show(a.dir, a.keys, a.n)
    sys.exit(0)
if a.cmd == "engine":  # только atlas_engine.db
    import us_engine_query
    us_engine_query.show(a.dir, a.query, a.n)
    sys.exit(0)
if a.cmd in ("edges", "gaps"):  # свои данные: atlas_edges.db, остальные базы не нужны
    import us_gaps
    if a.cmd == "edges": us_gaps.show_edges(a.dir, a.resref, a.n)
    else: us_gaps.gaps(a.dir, a.resref)
    sys.exit(0)
db = sqlite3.connect("file:%s?mode=ro" % path("atlas_cre.db").replace("\\", "/"), uri=True)
db.create_function("xp", 1, B.xp)
db.execute("pragma busy_timeout=5000")
for alias, n in (("e", "atlas_ext.db"), ("s", "atlas_spl.db")):
    db.execute("attach database ? as %s" % alias, ("file:%s?mode=ro" % path(n).replace("\\", "/"),))
_lp = os.path.join(a.dir, "atlas_links.db")  # legacy, не обязательна: только запасной путь, если нет новых баз
if os.path.isfile(_lp): db.execute("attach database ? as l", ("file:%s?mode=ro" % _lp.replace("\\", "/"),))
_bp = os.path.join(a.dir, "atlas_bif.db")
if os.path.isfile(_bp): db.execute("attach database ? as b", ("file:%s?mode=ro" % _bp.replace("\\", "/"),))  # слой BIF: b.bif_res, b.itm_flags
def trim_ints(*v):  # до последнего ненулевого, внутренние нули сохраняются (LevelInClassGT(…, 0, 11))
    v = list(v)
    while v and not v[-1]: v.pop()
    return [str(x) for x in v]
_kp = os.path.join(a.dir, "atlas_bcs.db")
HAS_BCS = os.path.isfile(_kp)
_dp = os.path.join(a.dir, "atlas_dlg.db")
HAS_DLG = os.path.isfile(_dp)
_rp = os.path.join(a.dir, "atlas_are.db")
HAS_ARE = os.path.isfile(_rp)
if HAS_ARE: db.execute("attach database ? as r", ("file:%s?mode=ro" % _rp.replace("\\", "/"),))  # разбор ARE: r.are_file/are_actor/are_script
_up = os.path.join(a.dir, "atlas_lua.db")
if os.path.isfile(_up): db.execute("attach database ? as u", ("file:%s?mode=ro" % _up.replace("\\", "/"),))  # Lua: u.lua_file/lua_func/lua_hook
_gp = os.path.join(a.dir, "atlas_2da.db")
if os.path.isfile(_gp): db.execute("attach database ? as g", ("file:%s?mode=ro" % _gp.replace("\\", "/"),))  # 2DA игры: g.da_file/da_cell
_xp = os.path.join(a.dir, "atlas_ids.db")
if os.path.isfile(_xp): db.execute("attach database ? as x", ("file:%s?mode=ro" % _xp.replace("\\", "/"),))  # IDS игры: x.ids_file/ids_sym
if HAS_DLG: db.execute("attach database ? as d", ("file:%s?mode=ro" % _dp.replace("\\", "/"),))  # разбор DLG: d.dlg_file/dlg_state/dlg_trans/dlg_ref
if HAS_BCS: db.execute("attach database ? as k", ("file:%s?mode=ro" % _kp.replace("\\", "/"),))  # разбор BCS: k.bcs_script/bcs_cond/bcs_act/bcs_ref
# актёры областей: свой разбор ARE (r.are_actor), без него -- legacy link_are_actor
ACT = "r.are_actor" if HAS_ARE else "l.link_are_actor"
def area_script(A):
    """Скрипт области: r.are_file.script (схема >=5), иначе e.are.script. Пустое поле: движок IWD2 берёт BCS с именем области (iwd2r CGameArea::Unmarshal; GemRB ForceAreaScript) [I]."""
    new = HAS_ARE and any(x[1] == "script" for x in db.execute("pragma r.table_info(are_file)"))
    r = db.execute("select upper(script) from %s=?" % ("r.are_file where res" if new else "e.are where upper(area)"), (A,)).fetchone()
    if r and r[0] and r[0] != "NONE": return r[0]
    return A.upper() if HAS_BCS and db.execute("select 1 from k.bcs_script where res=?", (A.upper(),)).fetchone() else ""
db.executescript("""
create temp view v_effect as
  select 'itm' src, resref, grp, ab, seq, opcode, target, power, p1, p2, timing, duration, resource, dice_thrown, dice_sides from e.itm_effect
  union all select 'spl', resref, grp, ab, seq, opcode, target, power, p1, p2, timing, duration, resource, dice_thrown, dice_sides from s.spl_effect;
create temp view v_creature as
  select c.*, n.name, (select group_concat(distinct upper(area)) from ACT a where upper(a.cre)=c.resref) areas,
         xp(c.cr) xp_party from cre c left join e.cre_name n on upper(n.resref)=c.resref;
create temp view v_actor as
  select upper(a.area) area, a.name actor, upper(a.cre) cre, c.ea, c.cr, c.hp, c.ac from ACT a join cre c on c.resref=upper(a.cre);
""".replace("ACT a", ACT + " a"))

B.cre_view(db)
B.rt_view(db, a.dir)

# случайные встречи: atlas_are (раскладка iwd2r, схема >=4), иначе старая atlas_ext. active = слот < числа существ точки [I]
ENC_NEW = HAS_ARE and bool(db.execute("select 1 from r.sqlite_master where name='are_rest_cre'").fetchone())
ENC_SRC = "atlas_are.db" if ENC_NEW else "atlas_ext.db (старый разбор; rebuild_all.py --only are)"
_s, _cre, _n, _on, _w = ("r", "c.cre", "s.n_cre", "s.activated", "c.weight") if ENC_NEW else ("e", "c.ref", "s.n_count", "s.enabled", "null")
db.executescript(f"""
create temp view v_enc as
  select upper(c.area) area, 'спавн' kind, s.name point, c.slot, upper({_cre}) cre, {_w} weight, c.slot<{_n} active, {_on} enabled, s.prob_day, s.prob_night
    from {_s}.are_spawn_cre c join {_s}.are_spawn s on s.area=c.area and s.idx=c.idx
  union all select upper(c.area), 'отдых', s.name, c.slot, upper({_cre}), {_w}, c.slot<{_n}, {_on}, s.prob_day, s.prob_night
    from {_s}.are_rest_cre c join {_s}.are_rest s on s.area=c.area;
""")
ENC_HDR = "| область | вид | точка | слот | CRE | вес | действующий | вкл | % днём | % ночью |\n|" + "---|" * 10
def enc_rows(where, val, lim=60):
    rows = db.execute(f"select area, kind, point, slot, cre, weight, active, enabled, prob_day, prob_night from v_enc where {where}=? order by area, kind, point, slot", (val,)).fetchall()
    print(f"## Случайные встречи (спавн/отдых), источник {ENC_SRC}: {len(rows)}")
    if rows:
        print(ENC_HDR)
        for r in rows[:lim]: print("| " + " | ".join("" if x is None else str(x) for x in r) + " |")
        if len(rows) > lim: print(f"… ещё {len(rows)-lim} (полный список: ctx.py sql по v_enc)")
    print()

HAS_OBJ = HAS_ARE and bool(db.execute("select 1 from r.sqlite_master where name='are_region'").fetchone())  # схема ARE >=6
NOT_COVERED = "\nНе включены действия диалогов [?]" if HAS_OBJ else "\nНе включены скрипты регионов, дверей, контейнеров (atlas_are.db старой схемы: rebuild_all.py --only are) и действия диалогов [?]"

def script_spawns(A):
    """CRE, создаваемые скриптами области, актёров, регионов, дверей и контейнеров (k.bcs_ref kind='cre'). Диалоги не входят."""
    src = {}
    x = area_script(A)
    if x: src[x] = "область"
    if HAS_ARE:
        for x, k in db.execute("select distinct upper(script), src from r.are_script where upper(area)=? order by src", (A,)):
            src.setdefault(x, {"region": "регион", "door": "дверь", "container": "контейнер"}.get(k, "актёр"))
    for (x,) in db.execute("select distinct upper(s.script) from v_actor v join cre_script s on s.resref=v.cre where v.area=?", (A,)): src.setdefault(x, "CRE актёра")
    out = []
    for x, how in sorted(src.items()):
        for val, fn, n in db.execute("select upper(val), fn, count(*) from k.bcs_ref where res=? and kind='cre' group by 1, 2", (x,)):
            out.append((val, x, how, fn, n))
    return sorted(out)

if a.cmd == "uses": a.cmd = "refs"  # uses = refs (одно и то же: кто ссылается на ресурс)
if a.cmd in ("var", "impact"): B.var_views(db, a.dir)
import us_ref_query
ref = us_ref_query.Ref(a.dir)  # названия эффектов и пометки «не работает» / «скрытое»; без atlas_ref.db отчёты как раньше
if a.cmd in ("get", "similar"):
    R = a.resref.upper()
    kinds = [r[0] for r in db.execute("select distinct ext from e.res where upper(resref)=?", (R,))]
    inCre = db.execute("select 1 from cre where resref=?", (R,)).fetchone(); inSpl = db.execute("select 1 from s.spl where resref=?", (R,)).fetchone()
    inItm = db.execute("select 1 from e.itm where upper(resref)=?", (R,)).fetchone(); inSto = db.execute("select 1 from e.sto where upper(resref)=?", (R,)).fetchone()
    inAre = db.execute("select 1 from e.are where upper(area)=?", (R,)).fetchone()
    types = [t for t, ok in (("CRE", inCre), ("ITM", inItm), ("SPL", inSpl), ("STO", inSto), ("ARE", inAre)) if ok]
    if not types: sys.exit(f"{R}: в базах не найден как CRE/ITM/SPL/STO/ARE (файлы в реестре e.res: {kinds or 'нет'}) [?]")
    HAS_BIF = os.path.isfile(os.path.join(a.dir, "atlas_bif.db"))
    def fx_lines(rows):
        for op, p1, res in rows:
            note = B.LUA_NOTE.get(res, "") if op == 500 else ""
            yield f"op{op}{ref.tag(op)} p1={p1}" + (f" >{res}" if res else "") + (f" — {note}" if note else "")
    if a.cmd == "get":
        print(f"# {R}: тип(ы) {', '.join(types)} [F]; файлы в реестре: " + "; ".join(f"{r[0]} [{r[1]}]" for r in db.execute("select ext, layer from e.res where upper(resref)=?", (R,))) + "\n")
        if "CRE" in types:
            c = db.execute("select name, cr, hp, ac, ea, race, class, gold, xp_party, scr_override, scr_combat, dialog from v_creature where resref=?", (R,)).fetchone()
            print("## CRE [F, override]\n| поле | значение |\n|---|---|")
            for k, v in zip(("имя", "CR", "HP", "AC", "EA", "раса", "класс", "gold(поле)", "XP пула партии (HoF)", "scr_override", "scr_combat", "dialog"), c): print(f"| {k} | {v} |")
            print("\nКлассы:", db.execute("select group_concat(class||':'||lvl) from cre_class where resref=?", (R,)).fetchone()[0])
            print("Где стоит:", db.execute("select group_concat(area||'/'||actor) from v_actor where cre=?", (R,)).fetchone()[0])
            print(f"Случайные встречи ({ENC_SRC}):", db.execute("select group_concat(distinct area||'/'||kind) from v_enc where cre=? and active", (R,)).fetchone()[0])
            print("\n### Предметы в слотах (файл: override|BIF|нет → ключ RT?)")
            for slot, it in db.execute("select slot, item from cre_item where resref=?", (R,)).fetchall():
                lay = [r[0] for r in db.execute("select distinct layer from e.res where upper(resref)=? and ext='.itm'", (it.upper(),))]
                if HAS_BIF and db.execute("select 1 from b.bif_res where resref=? and ext='ITM'", (it.upper(),)).fetchone(): lay.append("BIF(KEY)")
                print(f"- {slot}: {it} — " + (", ".join(lay) if lay else "нет файла (ключ RT? см. refs/dangling)") + (" [копия только в экспорте: слой в игре не подтверждён]" if lay == ["export"] else ""))
            print("\n### Эффекты в CRE"); [print("-", x) for x in fx_lines(db.execute("select opcode, p1, resource from cre_effect where resref=?", (R,)))]
            print("\n### Заклинания/умения:", [r for r in db.execute("select kind, spell from cre_spell where resref=?", (R,))][:60])
        if "ITM" in types:
            i = db.execute("select name, item_type, price, weight, n_abilities, description from e.itm where upper(resref)=?", (R,)).fetchone()
            print("## ITM [F]\n| поле | значение |\n|---|---|"); [print(f"| {k} | {v} |") for k, v in zip(("имя", "тип", "цена", "вес", "способностей", "описание"), (i[0], i[1], i[2], i[3], i[4], (i[5] or "")[:200].replace("\n", " ")))]
            print("\n### Эффекты"); [print("-", x) for x in fx_lines(db.execute("select opcode, p1, resource from e.itm_effect where upper(resref)=? order by grp, ab, seq", (R,)))]
            print("\nУ существ:", db.execute("select count(distinct resref) from cre_item where upper(item)=?", (R,)).fetchone()[0], "| в магазинах:", db.execute("select count(distinct store) from e.sto_sale where upper(item)=?", (R,)).fetchone()[0], "| в RT:", db.execute("select count(*) from v_rt where upper(item)=?", (R,)).fetchone()[0])
        if "SPL" in types:
            i = db.execute("select name, spell_type, level, school, n_abilities, description from s.spl where resref=?", (R,)).fetchone()
            print("## SPL [F]\n| поле | значение |\n|---|---|"); [print(f"| {k} | {v} |") for k, v in zip(("имя", "тип", "уровень", "школа", "способностей", "описание"), (i[0], i[1], i[2], i[3], i[4], (i[5] or "")[:200].replace("\n", " ")))]
            print("\n### Эффекты"); [print("-", x) for x in fx_lines(db.execute("select opcode, p1, resource from s.spl_effect where resref=? order by grp desc, ab, seq", (R,)))]
        if "STO" in types:
            st = db.execute("select name, type, sell_markup, buy_markup from e.sto where upper(resref)=?", (R,)).fetchone()
            print(f"## STO [F] {st}\n| предмет | запас | бесконечно |\n|---|---|---|"); [print("|", " | ".join(map(str, r)), "|") for r in db.execute("select item, stock, infinite from e.sto_sale where upper(store)=? order by seq", (R,))]
        if "ARE" in types:
            ar = db.execute("select * from e.are where upper(area)=?", (R,)).fetchone()
            print(f"## ARE [F] {ar}\nАктёров: {db.execute('select count(*) from v_actor where area=?', (R,)).fetchone()[0]}; CR существ: {db.execute('select min(cr), max(cr) from v_actor where area=?', (R,)).fetchone()}\n")
            enc_rows("area", R)
            if HAS_BCS:
                rows = script_spawns(R)
                print(f"## Создаются скриптами [F: текст скрипта; выполняется ли блок — [?]]: {len(rows)}\n| CRE | скрипт | откуда скрипт | действие | раз в тексте |\n|---|---|---|---|---|")
                for r in rows[:80]: print("|", " | ".join(map(str, r)), "|")
                if len(rows) > 80: print(f"… ещё {len(rows)-80}")
                print(NOT_COVERED)
            else: print("Скрипты: atlas_bcs.db нет (rebuild_all.py --only bcs) [?]")
    else:  # similar
        print(f"# Похожие на {R} [F; критерии ниже — [I], не метка игры]\n")
        if "CRE" in types:
            r0 = db.execute("select race, class, cr, general, ea from cre where resref=?", (R,)).fetchone()
            print(f"Критерий: та же раса/класс/general/EA, CR ±2 (исходный: раса {r0[0]}, класс {r0[1]}, CR {r0[2]}).\n| CRE | имя | CR | HP | AC | области |\n|---|---|---|---|---|---|")
            for r in db.execute("select resref, name, cr, hp, ac, areas from v_creature where resref<>? and race=? and class=? and general=? and ea=? and cr between ?-2 and ?+2 order by abs(cr-?), resref limit ?", (R, r0[0], r0[1], r0[3], r0[4], r0[2], r0[2], r0[2], a.n)): print("|", " | ".join("" if x is None else str(x) for x in r), "|")
        elif "ITM" in types:
            i0 = db.execute("select item_type, price from e.itm where upper(resref)=?", (R,)).fetchone()
            print(f"Критерий: тот же тип ({i0[0]}), цена в 0,5–2×{i0[1]}.\n| ITM | имя | цена |\n|---|---|---|")
            for r in db.execute("select resref, name, price from e.itm where upper(resref)<>? and item_type=? and price between ? and ? order by abs(price-?), resref limit ?", (R, i0[0], i0[1] // 2, i0[1] * 2, i0[1], a.n)): print("|", " | ".join("" if x is None else str(x) for x in r), "|")
        elif "SPL" in types:
            s0 = db.execute("select spell_type, level, school from s.spl where resref=?", (R,)).fetchone()
            print(f"Критерий: тип/уровень/школа совпадают ({s0}).\n| SPL | имя |\n|---|---|")
            for r in db.execute("select resref, name from s.spl where resref<>? and spell_type=? and level=? and school=? order by resref limit ?", (R, *s0, a.n)): print("|", " | ".join("" if x is None else str(x) for x in r), "|")
        else: print("similar: для этого типа не реализовано [?]")
    sys.exit(0)
if a.cmd == "impact":
    R = a.resref.upper()
    q1 = lambda sql, par=(R,): db.execute(sql, par).fetchall()
    layers = q1("select ext, layer, sha1 from e.res where upper(resref)=?")
    inBif = bool(db.execute("select 1 from b.bif_res where resref=?", (R,)).fetchone()) if os.path.isfile(os.path.join(a.dir, "atlas_bif.db")) else None
    print(f"# Влияние правки {R} [F; счётчики полные, без LIMIT]\n")
    print("Слои:", "; ".join(f"{e} [{l}]" for e, l, _ in layers) or "нет в реестре e.res", "| в BIF:", {True: "да", False: "нет", None: "не проверено (нет atlas_bif.db)"}[inBif])
    print("Правка идёт только компонентом WeiDU `US_*` в override (перекрывает BIF); игровые файлы не правятся. Перед правкой проверить пересечение с EE/MPO (реестр C9/C10, B16) — автоматически не определяется [?].\n")
    rows = []
    def add(what, n, detail=""): rows.append((what, n, detail))
    if db.execute("select 1 from cre where resref=?", (R,)).fetchone():
        add("области (актёры)", len(q1("select 1 from v_actor where cre=?")), ", ".join(sorted({r[0] for r in q1("select area from v_actor where cre=?")})))
        add("спавн/отдых областей", len(q1("select 1 from v_enc where cre=?")), ", ".join(sorted({f"{r[0]}/{r[1]}" for r in q1("select area, kind from v_enc where cre=?")})))
        lc = q1("select dialog, scr_override, scr_combat, scr_special1, death1, death2, death3, f_dead, f_kill from v_cre where resref=?")
        if lc:
            dlg, so, sc, s1, d1, d2, d3, fd, fk = lc[0]
            if dlg: add(f"диалог {dlg}: другие существа с ним", len(q1("select 1 from v_cre where dialog=? and resref<>?", (dlg, R))))
            for sn in (so, sc, s1):
                if sn and sn.upper() not in ("NONE", ""): add(f"скрипт {sn}: другие существа с ним", len(q1("select 1 from v_cre where (scr_override=? or scr_combat=? or scr_special1=?) and resref<>?", (sn, sn, sn, R))))
            for v in {d1, d2, d3} - {None, ""}:
                us = q1("select access, src_type, src from v_vu where var=upper(?)", (v,))
                add(f"переменная смерти {v}: читают", sum(1 for u in us if u[0] == "read"), ", ".join(sorted({u[2] for u in us if u[0] == "read"})[:12]))
                add(f"переменная смерти {v}: пишут", sum(1 for u in us if u[0] != "read"))
        add("предметов в инвентаре (шт.)", q1("select count(*) from cre_item where resref=?")[0][0])
    if db.execute("select 1 from e.itm where upper(resref)=?", (R,)).fetchone() or q1("select 1 from cre_item where upper(item)=? limit 1"):
        add("существ с предметом (прямо по RESREF)", q1("select count(distinct resref) from cre_item where upper(item)=?")[0][0])
        add("магазинов (прямо по RESREF)", q1("select count(distinct store) from e.sto_sale where upper(item)=?")[0][0], ", ".join(r[0] for r in q1("select distinct store from e.sto_sale where upper(item)=?")[:12]))
        add("строк RT-таблиц (добыча)", q1("select count(*) from v_rt where upper(item)=?")[0][0], ", ".join(sorted({f"{r[0]}:{r[1]}" for r in q1("select tbl,row from v_rt where upper(item)=?")})[:12]))
        # магазины, контейнеры и инвентари часто называют не сам предмет, а ключ RT: без этого счётчики выше занижены
        import us_gaps
        via, no_boxes = us_gaps.via_keys(a.dir, R)
        if via is None: add("источники через ключ RT", "?", "не проверены: нет atlas_edges.db")
        else:
            for label, got in via: add(label + ", через ключ RT", len(got), ", ".join(got[:12]) + (" …" if len(got) > 12 else ""))
            if no_boxes: add("контейнеры", "?", "не прочитаны (нет are_item): rebuild_all.py --only are,edges")
        if HAS_DLG:
            dr = q1("select distinct res from d.dlg_ref where upper(val)=? or upper(extra) like ? order by res", (R, "%" + R + "%"))
            add("диалоги (ссылки в условиях и действиях)", len(dr), ", ".join(r[0] for r in dr[:12]))
        else: add("диалоги (эффекты/действия)", q1("select count(*) from l.link_dlg_effect where upper(arg1)=? or upper(arg2)=? or upper(arg3)=?", (R, R, R))[0][0])
    if db.execute("select 1 from s.spl where resref=?", (R,)).fetchone() or q1("select 1 from cre_spell where spell=? limit 1"):
        add("существ со спеллом", q1("select count(distinct resref) from cre_spell where spell=?")[0][0])
    add("эффекты (ITM/SPL), где ресурс — цель", q1("select count(*) from v_effect where upper(resource)=?")[0][0])
    if not HAS_BCS: add("скрипты (ссылки link_script_ref)", q1("select count(*) from l.link_script_ref where upper(arg1)=?")[0][0], ", ".join(sorted({r[0] for r in q1("select script from l.link_script_ref where upper(arg1)=?")})[:12]))
    if HAS_BCS:
        kr = q1("select kind, count(*), count(distinct res), group_concat(distinct res) from k.bcs_ref where upper(val)=? or upper(extra) like ? group by kind", (R, "%" + R + "%"))
        for kd, n, ns, lst in kr: add(f"BCS: ссылки вида {kd}", n, f"скриптов {ns}: " + ", ".join(sorted(lst.split(","))[:12]))
        if not kr: add("BCS: ссылки (все скрипты override+BIF)", 0)
    print("| что затронуто | сколько | детали |\n|---|---|---|")
    for w, n, d in rows: print(f"| {w} | {n} | {d} |")
    if HAS_BCS:
        print("\nНе покрыто [?]: содержимое контейнеров ARE (см. edges); Lua IEex (динамические имена); ссылки в BCS по числовому ID заклинания видны только если номер сопоставлен файлу (метка [I] в extra); имена объектов (objname) — это скриптовые имена, не обязательно resref CRE.")
    else:
        print("\nНе покрыто [?]: скрипты — в `link_script_ref` только условия Dead/Exists (188 скриптов), полного разбора триггеров и действий BCS нет (результат «0 скриптов» ≠ «нет ссылок»; соберите `rebuild_all.py --only bcs`);  содержимое контейнеров ARE, Lua IEex (динамические имена).")
    sys.exit(0)
if a.cmd == "manifest":
    mp = os.path.join(a.dir, "atlas_manifest.db")
    if not os.path.isfile(mp): sys.exit("СТОП: нет atlas_manifest.db (py repo\\scripts\\us_manifest.py --game ... --dir ...)")
    m = sqlite3.connect(mp); want = lambda x: a.part in ("all", x)
    if a.part == "summary":
        kv = dict(m.execute("select k, v from manifest"))
        print("# Манифест Atlas, кратко [F]")
        for k in ("built_at", "game_path", "sha1:WeiDU.log", "sha1:dialog.tlk"): print(f"{k}: {kv.get(k, '?')}")
        print("базы изменены:", ", ".join(f"{k[8:-3]} {v[:10]}" for k, v in sorted(kv.items()) if k.startswith("dbmtime:")))
        mods = collections.Counter(str(r[0]).upper().replace("SETUP-", "").replace(".TP2", "") for r in m.execute("select * from components"))
        print(f"компонентов WeiDU: {sum(mods.values())}:", ", ".join(f"{k} {v}" for k, v in mods.items()))
        print("Подробно: part=components | tables")
    else:
        print("# Манифест сборки Atlas [F]")
        if want("all"):
            print("\n| ключ | значение |\n|---|---|")
            for k, v in m.execute("select k, v from manifest order by k"): print(f"| {k} | {v} |")
        if want("components"):
            print("\n## Компоненты WeiDU (WeiDU.log)\n| tp2 | № | название |\n|---|---|---|")
            for r in m.execute("select * from components"): print("|", " | ".join(map(str, r)), "|")
        if want("tables"):
            print("\n## Строк в таблицах\n| база | таблица | строк |\n|---|---|---|")
            for r in m.execute("select * from table_counts"): print("|", " | ".join(map(str, r)), "|")
elif a.cmd == "sql":
    # только чтение: ATTACH, запись, PRAGMA и прочее отклоняются до выполнения запроса
    ok = (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE)
    db.set_authorizer(lambda action, *x: sqlite3.SQLITE_OK if action in ok else sqlite3.SQLITE_DENY)
    try:
        cur = db.execute(a.query)
        if not cur.description: sys.exit("СТОП: нужен запрос SELECT")
        print(" | ".join(d[0] for d in cur.description))
        for i, r in enumerate(cur):
            if a.limit and i >= a.limit: print(f"… обрезано на {a.limit} строках, это не полный результат: сузь запрос (WHERE, LIMIT/OFFSET)"); break
            print(" | ".join(map(str, r)))
    except sqlite3.Error as e: sys.exit(f"СТОП: SQL: {e}")
elif a.cmd == "schema":
    dbs = [x[1] for x in db.execute("pragma database_list")]
    for al in dbs:
        for (t,) in db.execute(f"select name from {al}.sqlite_{'temp_' if al == 'temp' else ''}master where type in ('table','view') order by name" if al != "temp" else "select name from sqlite_temp_master where type in ('table','view') order by name").fetchall():
            cols = [c[1] for c in db.execute(f"pragma {al}.table_info({t})")]
            if not a.table: print(f"{al}.{t}({', '.join(cols)})")
            elif a.table.lower() in (t.lower(), f"{al}.{t}".lower()): print(f"{al}.{t}({', '.join(cols)})")
elif a.cmd == "search":
    db.create_function("cf", 1, lambda v: str(v).casefold() if v is not None else "")
    T = a.text.casefold()
    sources = (("CRE", "select c.resref, n.name from cre c left join e.cre_name n on upper(n.resref)=c.resref"),
               ("ITM", "select upper(resref), name from e.itm"), ("SPL", "select resref, name from s.spl"),
               ("STO", "select upper(resref), name from e.sto"), ("ARE", "select upper(area), '' from e.are"))
    if HAS_BCS: sources += (("BCS", "select res, '' from k.bcs_script"),)
    if HAS_DLG: sources += (("DLG", "select res, '' from d.dlg_file"),)
    want = a.kind.upper()
    for kind, q in sources:
        if want and kind != want: continue
        w = f"with q(res, name) as ({q}) select res, name from q where instr(cf(res), ?) or instr(cf(name), ?)"
        total = db.execute(f"select count(*) from ({w})", (T, T)).fetchone()[0]
        if not total: continue
        print(f"## {kind}: {total}" + (f" (показано {a.n})" if total > a.n else ""))
        for r in db.execute(w + " order by res limit ?", (T, T, a.n)): print(f"{r[0]} | {r[1] or ''}")
elif a.cmd == "dangling":
    bp = os.path.join(a.dir, "atlas_bif.db")
    if not os.path.isfile(bp): sys.exit("СТОП: нет atlas_bif.db (py scripts\\us_key_index.py ...)")
    q = """select upper(i.item) it, count(*) slots, count(distinct i.resref) cres from cre_item i
           where upper(i.item) not in (select upper(resref) from e.res where ext='.itm')
             and upper(i.item) not in (select resref from b.bif_res where ext='ITM') group by 1"""
    rows = db.execute(q).fetchall()
    print("# Предметы из CRE без файла в override и BIF [F; override+KEY]. Это в основном ключи RT-таблиц (RT_NORM/RT_FURY), не битые ссылки\n")
    print(f"Разных предметов: {len(rows)}; слотов: {sum(r[1] for r in rows)}\n")
    print("По префиксу:", collections.Counter(r[0][:4] for r in rows).most_common(15), "\n")
    print("| предмет | слотов | существ |\n|---|---|---|")
    for r in sorted(rows, key=lambda r: -r[1])[:40]: print("|", " | ".join(map(str, r)), "|")
    bad = {r[0] for r in rows}
    cr = db.execute("select resref, item from cre_item").fetchall()
    n = len({c for c, i in cr if i.upper() in bad}); print(f"\nСуществ хотя бы с одним таким предметом: {n} из {db.execute('select count(*) from cre').fetchone()[0]}")
elif a.cmd == "refs":
    R = a.resref.upper()
    print(f"# Где встречается {R}\n\nМетки: [F] файл (override); счётчики полные, без LIMIT. «Нет строк» = нет в этих таблицах, не «нет в игре» (правило 5).\n")
    def tbl(title, hdr, sql, params=(R,), lim=40, show=None):
        rows = db.execute(sql, params).fetchall()
        print(f"## {title}: {len(rows)}")
        if rows:
            print("| " + " | ".join(hdr) + " |\n|" + "---|" * len(hdr))
            for r in rows[:lim]: print("| " + " | ".join("" if x is None else str(x) for x in (show(r) if show else r)) + " |")
            if len(rows) > lim: print(f"… ещё {len(rows)-lim} (полный список: ctx.py sql)")
        print()
    tbl("Сам ресурс (реестр)", ["ext", "слой", "путь"], "select ext, layer, path from e.res where upper(resref)=?")
    tbl("Предмет: у каких существ в инвентаре", ["CRE", "имя", "слот", "где стоит"], "select i.resref, n.name, i.slot, (select group_concat(distinct upper(area)) from " + ACT + " a where upper(a.cre)=i.resref) from cre_item i left join e.cre_name n on upper(n.resref)=i.resref where upper(i.item)=? order by 1")
    tbl("Предмет: в магазинах", ["STO", "запас", "бесконечно"], "select store, stock, infinite from e.sto_sale where upper(item)=?")
    tbl("Предмет: в RT-таблицах (добыча)", ["таблица", "строка", "колонка"], "select tbl, row, col from v_rt where upper(item)=?")
    if db.execute("select 1 from v_rt where upper(item)=?", (R,)).fetchone():
        import us_gaps
        via, no_boxes = us_gaps.via_keys(a.dir, R)
        if via is None: print("## Через ключ RT: не проверено, нет atlas_edges.db [?]\n")
        else:
            print("## Через ключ RT (в строках выше, «по RESREF», их нет): %s" % ("источников нет" if not via else ""))
            for label, got in via: print("- %s: %d (%s%s)" % (label, len(got), ", ".join(got[:20]), " …" if len(got) > 20 else ""))
            if no_boxes: print("- [?] контейнеры не прочитаны (нет are_item)")
            print()
    tbl("Заклинание/умение: у каких существ", ["CRE", "имя", "вид"], "select s.resref, n.name, s.kind from cre_spell s left join e.cre_name n on upper(n.resref)=s.resref where upper(s.spell)=? order by 1")
    tbl("Ресурс как цель эффекта (опкод 500/402/146/147…)", ["источник", "ресурс-источник", "опкод", "p1"], "select src, resref, opcode, p1 from v_effect where upper(resource)=? order by 1,2", show=lambda r: (r[0], r[1], f"{r[2]}{ref.tag(r[2])}", r[3]))
    tbl("Существо: где стоит в областях", ["область", "актёр", "EA"], "select area, actor, ea from v_actor where cre=? order by 1")
    if db.execute("select 1 from v_enc where cre=?", (R,)).fetchone(): enc_rows("cre", R)
    if not HAS_DLG: tbl("Диалоги: эффекты/действия со ссылкой", ["диалог", "состояние", "вид", "arg1", "arg2"], "select dlg, state, kind, arg1, arg2 from l.link_dlg_effect where upper(arg1)=? or upper(arg2)=? or upper(arg3)=?", (R, R, R))
    if not HAS_BCS: tbl("Скрипты: эффекты и ссылки", ["скрипт", "блок", "вид", "fn", "arg1"], "select script, block, kind, fn, arg1 from l.link_script_effect where upper(arg1)=? or upper(arg2)=? or upper(arg3)=? union select script, block, kind, fn, arg1 from l.link_script_ref where upper(arg1)=?", (R, R, R, R))
    tbl("Существа, у которых это значение стоит в слоте скрипта (cre_script)", ["существо", "слот", "смещение"], "select resref, slot, printf('0x%X', off) from cre_script where script=? order by resref, slot limit 200", (R,))
    if HAS_ARE:
        tbl("Объекты ARE, у которых это значение стоит в слоте скрипта (atlas_are, override+BIF)", ["область", "объект", "CRE", "источник", "слот"], "select area, name, cre, src, slot from r.are_script where script=? order by area, idx limit 300", (R,))
    else:
        print("ARE: atlas_are.db нет (rebuild_all.py --only are) [?]\n")
    if os.path.isfile(os.path.join(a.dir, "atlas_2da.db")):
        tbl("2DA (override+BIF): ячейки со значением", ["таблица", "строка", "колонка", "значение"], "select c.res, c.row_label, c.col_name, c.val from g.da_cell c where upper(c.val)=? order by c.res, c.row_idx, c.col_idx", (R,))
    else:
        print("2DA: atlas_2da.db нет (rebuild_all.py --only 2da) [?]\n")
    if HAS_BCS:
        tbl("BCS (полный разбор override+BIF): ссылки на значение", ["скрипт", "блок", "сторона", "функция", "вид", "имя/область/примечание"], "select res, blk, case side when 'C' then 'условие' else 'действие' end, fn, kind, val||' '||extra from k.bcs_ref where upper(val)=? or upper(extra) like ? order by res, blk", (R, "%" + R + "%"))
    else:
        print("BCS: atlas_bcs.db нет — разбор скриптов не выполнен (rebuild_all.py --only bcs) [?]\n")
    if HAS_DLG:
        tbl("DLG (полный разбор override+BIF): ссылки на значение", ["диалог", "состояние", "переход", "сторона", "функция", "вид", "примечание"], "select res, st, tr, case side when 'C' then 'условие' else 'действие' end, fn, kind, val||' '||extra from d.dlg_ref where upper(val)=? or upper(extra) like ? order by res, st, tr", (R, "%" + R + "%"))
elif a.cmd == "var":
    V = a.name.upper()
    SC = ""
    if V.startswith("VAR:"): V = V[4:]
    if ":" in V: SC, V = V.split(":", 1)  # GLOBAL:ИМЯ, MYAREA:ИМЯ - так переменные пишут edges и forest
    print(f"# Переменная {V}{' (область ' + SC + ')' if SC else ''}: кто читает и пишет [F; без LIMIT; регистр не важен]\n")
    if not HAS_BCS: print("BCS: atlas_bcs.db нет (rebuild_all.py --only bcs) [?]\n")
    else:
        rows = db.execute("select res, side, fn, kind, upper(extra) sc, count(*) n from k.bcs_ref where kind in ('var_read','var_write','timer') and upper(val)=? group by res, side, fn, kind, sc order by sc, kind, res", (V,)).fetchall()
        rows = [r for r in rows if not SC or r[4] == SC]
        print(f"## BCS (override+BIF): {len(rows)} групп, скриптов {len({r[0] for r in rows})}\n| область | вид | функция | скрипт | число |\n|---|---|---|---|---|")
        for res, side, fn, kd, sc, n in rows[:80]: print(f"| {sc} | {kd} | {fn} | {res} | {n} |")
        if len(rows) > 80: print(f"… ещё {len(rows)-80}")
        print()
    if HAS_DLG:
        rows = db.execute("select res, st, tr, side, fn, kind, upper(extra) from d.dlg_ref where kind in ('var_read','var_write','timer') and upper(val)=? order by 7, kind, res", (V,)).fetchall()
        rows = [r for r in rows if not SC or r[6] == SC]
        print(f"## Диалоги (DLG из игры, override+BIF): {len(rows)}; диалогов {len({r[0] for r in rows})}\n| область | вид | функция | диалог | состояние | переход |\n|---|---|---|---|---|---|")
        for res, st, tr, side, fn, kd, sc in rows[:80]: print(f"| {sc} | {kd} | {fn} | {res} | {st} | {tr} |")
        if len(rows) > 80: print(f"… ещё {len(rows)-80}")
        print()
    for t, sql in (("Писатели движка при смерти существ (CRE/актёр ARE)", "select src_type, src, access, fn, n from v_vu where var=? and src_type in ('cre','are_actor') order by 1,2"),
                   ("Статус переменной", "select status from v_vr where var=?"),
                   ("Переменные смерти существ (CRE)", "select resref, case when upper(death1)=? then 'death1' when upper(death2)=? then 'death2' when upper(death3)=? then 'death3' when upper(f_dead)=? then 'f_dead' else 'f_kill' end from v_cre where upper(death1)=? or upper(death2)=? or upper(death3)=? or upper(f_dead)=? or upper(f_kill)=?")):
        par = (V,) * sql.count("?")
        rows = db.execute(sql, par).fetchall()
        print(f"## {t}: {len(rows)}")
        for r in rows[:60]: print("- " + " | ".join(map(str, r)))
        print()
    print("Искали: BCS и DLG из игры, смерть существ (CRE, актёры ARE). Не искали [?]: Lua IEex, записи переменных в самом движке, сохранения.")
    sys.exit(0)
elif a.cmd == "script":
    R = a.resref.upper()
    if not HAS_BCS: sys.exit("СТОП: нет atlas_bcs.db (py scripts\\rebuild_all.py ... --only bcs)")
    sc = db.execute("select layer, has_bif, bif, size, n_blocks, n_cond, n_act, err from k.bcs_script where res=?", (R,)).fetchone()
    if not sc: sys.exit(f"{R}: в atlas_bcs.db нет (override+BIF) [?]")
    print(f"# Скрипт {R}: слой {sc[0]}" + (" (перекрывает BIF)" if sc[0] == "override" and sc[1] else "") + f" {sc[2]}; {sc[3]} байт; блоков {sc[4]}, условий {sc[5]}, действий {sc[6]}" + (f"; ОШИБКА РАЗБОРА: {sc[7]}" if sc[7] else "") + "\n\nТекст — вид BAF по структуре BCS [F]; имена функций из IDS [F]; аргументы в порядке сигнатуры IDS [I]; идентификаторы объектов расшифрованы по OBJECT.IDS, фильтры объекта (F…) — сырые числа [?]. Не официальная декомпиляция." + ("\nПосле // - пометки справочника движка (ctx.py ref), по коду движка, в игре не проверено [F код]." if ref.db else "") + "\n```")
    HAS_SIG = any(r[1] == "sig" for r in db.execute("pragma k.table_info(bcs_cond)"))
    def fmt(fn, sig, objs, ints, x, y, s1, s2):
        """Аргументы в порядке сигнатуры IDS (S/I/O/P); область+имя разбираются как в разборе BCS [I]."""
        if not sig: return ", ".join([o for o in objs if o] + [str(v) for v in ints if v] + ['"%s"' % s for s in (s1, s2) if s])
        ps = sig.split("|"); strs = [s1, s2]
        if any(p.startswith("S:Name") for p in ps) and s2 == "" and len(s1) > 6: strs = [s1[6:].lstrip(":"), s1[:6]]
        io = iter(objs); ii = iter(ints); si = iter(strs); out = []
        for p in ps:
            t = p[:1]
            if t == "O": o = next(io, ""); out.append(o or "-")
            elif t == "I": out.append(str(next(ii, 0)))
            elif t == "S": out.append('"%s"' % next(si, ""))
            elif t == "P": out.append("[%d.%d]" % (x, y))
        return ", ".join(out)
    cs = collections.defaultdict(list); ac = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in db.execute("select blk, neg, fn, p1, p2, p3, s1, s2, obj, " + ("sig" if HAS_SIG else "''") + ", tid from k.bcs_cond where res=? order by blk, ord", (R,)): cs[r[0]].append(r)
    for r in db.execute("select blk, resp, weight, fn, p1, p2, p3, x, y, s1, s2, o0, o1, o2, " + ("sig" if HAS_SIG else "''") + ", aid from k.bcs_act where res=? order by blk, resp, ord", (R,)): ac[r[0]][(r[1], r[2])].append(r)
    def note(kind, i):
        n = ref.fn_note(kind, i)
        return "  // " + n if n else ""
    for b in sorted(set(cs) | set(ac)):
        print("IF")
        for _, neg, fn, p1, p2, p3, s1, s2, obj, sig, tid in cs[b]:
            print("  %s%s(%s)%s" % ("!" if neg else "", fn, fmt(fn, sig, [obj], [p1, p2, p3], 0, 0, s1, s2), note("trigger", tid)))
        print("THEN")
        for (ri, w), al in sorted(ac[b].items()):
            print("  RESPONSE #%d" % w)
            for _, _, _, fn, p1, p2, p3, x, y, s1, s2, o0, o1, o2, sig, aid in al:
                print("    %s%s(%s)%s" % ("[от %s] " % o0 if o0 else "", fn, fmt(fn, sig, [o1, o2], [p1, p2, p3], x, y, s1, s2), note("action", aid)))
        print("END")
    print("```")
elif a.cmd == "lua":
    # Lua IEex: определения функции, вызовы из BCS, эффекты опкода 500 с таким resource, адреса в патчах
    N = a.name
    print(f"# Lua: {N} [F; индекс построчный, не полный парсер Lua, I]\n")
    try:
        defs = db.execute("select file, line, kind from u.lua_func where name=? or name like ? order by file, line", (N, "%." + N)).fetchall()
    except sqlite3.OperationalError:
        sys.exit("СТОП: нет atlas_lua.db (rebuild_all.py --only lua)")
    print(f"## Определения: {len(defs)}")
    for f_, l_, k_ in defs[:a.n]: print(f"- override\\{f_}:{l_} ({k_})")
    print()
    rr = db.execute("select res, blk, side, fn, val from k.bcs_ref where kind='lua' and val like ? order by res, blk", ("%" + N + "%",)).fetchall() if HAS_BCS else []
    print(f"## Вызовы из BCS: {len(rr)}")
    for r_ in rr[:a.n]: print(f"- {r_[0]} блок {r_[1]} {r_[2]} {r_[3]}: {r_[4][:100]}")
    print()
    ee = db.execute("select resref, grp, opcode, p1, p2 from v_effect where resource=? limit 200", (N,)).fetchall()
    print(f"## Эффекты (опкод 500/402 и др.) с resource={N}: {len(ee)}")
    for e_ in ee[:a.n]: print(f"- {e_[0]} ({e_[1]}) op{e_[2]} p1={e_[3]} p2={e_[4]}")
    print()
elif a.cmd == "chain":
    # Цепочка «скрипт -> носитель -> предмет у носителя»: DECLARED (в тексте) / CARRIED (есть носитель) / STOCKED (предмет есть у носителя). OBSERVED — только игрой [V].
    R = a.resref.upper()
    if not HAS_BCS: sys.exit("СТОП: нет atlas_bcs.db (rebuild_all.py --only bcs)")
    sc = db.execute("select layer, has_bif from k.bcs_script where res=?", (R,)).fetchone()
    if not sc: sys.exit(f"{R}: в atlas_bcs.db нет (override+BIF) [?]")
    print(f"# Цепочка скрипта {R} (слой {sc[0]}) [F; STOCKED считается по CRE (override+BIF слой merged), без учёта подмены предметов движком]\n")
    items = collections.defaultdict(set)
    for fn, side, val in db.execute("select fn, side, val from k.bcs_ref where res=? and kind='item'", (R,)):
        items[val.strip().upper()].add(("усл." if side == "C" else "дейст.") + ":" + fn)
    print("## DECLARED: предметы в тексте скрипта")
    if not items: print("нет ссылок на предметы\n")
    else:
        print("| предмет | где в скрипте |\n|---|---|")
        for it, f in sorted(items.items()): print(f"| {it} | {', '.join(sorted(f))} |")
        print()
    cre_c = [(r[0], r[1]) for r in db.execute("select resref, slot from cre_script where upper(script)=? order by resref, slot", (R,))]
    are_c = [r for r in db.execute("select s.area, s.idx, s.name, s.cre, s.slot, a.diff from r.are_script s join r.are_actor a on a.area=s.area and a.idx=s.idx where upper(s.script)=? and s.src in ('actor','embedded') order by s.area, s.idx", (R,))] if HAS_ARE else []
    print("## CARRIED: кто держит скрипт в слоте")
    print(f"- существ CRE: {len(cre_c)} (разных {len({c for c, _ in cre_c})}); актёров ARE: {len(are_c)}" + ("" if HAS_ARE else " [atlas_are.db нет: rebuild_all.py --only are]"))
    ch = db.execute("select distinct res, fn from k.bcs_ref where kind='script' and upper(val)=?", (R,)).fetchall()
    print(f"- ссылок на этот скрипт из других BCS ({len(ch)}): " + (", ".join(f"{x[0]}:{x[1]}" for x in ch[:10]) if ch else "нет") + "\n")
    carriers = {}
    for c, sl in cre_c: carriers.setdefault(c.upper(), []).append("CRE:" + sl)
    for ar, ix, nm, cr, sl, df in are_c: carriers.setdefault(cr.upper(), []).append(f"{ar}:{nm}:{sl}:d{df}")
    if not carriers:
        print("Носителей нет ни в слотах CRE, ни в слотах актёров ARE: скрипт никому не назначен через эти поля [F]; другие пути (Lua IEex, ChangeAIScript в DLG) не проверены [?].")
    elif items:
        print("## STOCKED: есть ли нужный предмет у носителя (по CRE)")
        print("| предмет | CRE-носителей | настоящий предмет | только RT-ключ (RT_NORM / RT_FURY) | нет | примеры без предмета |\n|---|---|---|---|---|---|")
        for it in sorted(items):
            real = 0; kn = 0; kf = 0; no = []; 
            for c in carriers:
                if db.execute("select 1 from cre_item where upper(resref)=? and upper(item)=? limit 1", (c, it)).fetchone(): real += 1; continue
                tb = {x[0] for x in db.execute("select distinct k.tbl from cre_item i join v_rt k on upper(k.row)=upper(i.item) where upper(i.resref)=? and upper(k.item)=?", (c, it))}
                if "RT_NORM" in tb or "RT_FURY" in tb:
                    kn += "RT_NORM" in tb; kf += "RT_FURY" in tb
                else: no.append(c)
            print(f"| {it} | {len(carriers)} | {real} | {kn} / {kf} | {len(no)} | {', '.join(no[:a.n])} |")
        print("\nЧтение: «настоящий предмет» — HasItem на живом существе может быть истинным; «только RT-ключ» — истинно лишь если движок подменяет ключ до смерти [?] (E4/E5); «нет» — условие ложно, если предмет не выдаётся иначе (диалог/скрипт) [I].")
        print("\nПримеры носителей: " + "; ".join(f"{c} ({', '.join(v[:2])})" for c, v in list(carriers.items())[:a.n]))
    print("\n## OBSERVED: в игре — [?] не проверено (нужен тест)")
elif a.cmd == "boss":
    B.boss(types.SimpleNamespace(db=path("atlas_cre.db"), ext=path("atlas_ext.db"), links=path("atlas_links.db", must=False), spl=path("atlas_spl.db"), area=a.area, cr=a.cr, ref=a.ref))
elif a.cmd == "forest" and a.area:
    import us_area_add
    us_area_add.show(db, a.area, a.cre, B.xp, "обычная сложность" if B.XP_OFF == 0 else "HoF, CR+10")
    A = a.area.upper()
    if db.execute("select 1 from r.are_file where upper(res)=?", (A,)).fetchone():
        print()
        enc_rows("area", A)
        if HAS_BCS:
            made = sorted({r[0] for r in script_spawns(A)})
            print("## Уже создаются скриптами области и объектов [F: текст; выполняется ли блок - ?]: %s\n" % (", ".join(made) or "нет"))
        other = db.execute("select min(v.cr), max(v.cr) from v_actor v join e.are f on upper(f.area)=v.area where f.forest=1 and v.ea>200 and v.hp<900").fetchone()
        print("Для сравнения: CR врагов во всех областях с флагом Forest %s-%s [F]. Список областей: pack forest без --area." % other)
elif a.cmd == "forest":
    print("# Пакет «монстр в лес»\n\nМетки: [F] файл (override), [I] вывод, [H] гипотеза. «Лес» = флаг Forest в ARE (0x48 бит 4) [F]; подходит ли это вашему определению леса [?].\n")
    areas = [r[0].upper() for r in db.execute("select area from e.are where forest=1 order by area")]
    print(f"Областей с флагом: {len(areas)}.\n\n| Область | вр. (враги) | CR мин–макс | HP средн. | XP врагов на партию [I] | rest-энкаунтер | spawn-точек | отдых запрещён |\n|---|---|---|---|---|---|---|---|")
    allcr = collections.Counter()
    for A in areas:
        r = db.execute("select count(*), min(cr), max(cr), round(avg(hp)), sum(xp(cr)) from v_actor where area=? and ea>200 and hp<900", (A,)).fetchone()
        rest = db.execute("select group_concat(distinct cre) from v_enc where area=? and kind='отдых' and active", (A,)).fetchone()[0] or "—"
        spn = db.execute(f"select count(*) from {_s}.are_spawn where upper(area)=?", (A,)).fetchone()[0]
        nd = db.execute("select rest_disabled from e.are where upper(area)=?", (A,)).fetchone()[0]
        for (c,) in db.execute("select cr from v_actor where area=? and ea>200 and hp<900", (A,)): allcr[c] += 1
        print(f"| {A} | {r[0]} | {r[1] if r[0] else '—'}–{r[2] if r[0] else '—'} | {r[3] or '—'} | {r[4] or 0} | {rest} | {spn} | {nd} |")
    if HAS_BCS:
        print("\n## Существа, создаваемые скриптами области и её объектов [F: текст; выполняется ли блок — [?]]\n| область | CRE (имя, CR, EA) |\n|---|---|")
        for A in areas:
            names = []
            for c in sorted({r[0] for r in script_spawns(A)}):
                i = db.execute("select coalesce(name,''), cr, ea from v_creature where resref=?", (c,)).fetchone()
                names.append(f"{c} ({i[0]}, CR{i[1]}, EA{i[2]})" if i else f"{c} (нет в cre)")
            if names: print(f"| {A} | {'; '.join(names)} |")
        print(NOT_COVERED)
    else: print("\nСкрипты: atlas_bcs.db нет (rebuild_all.py --only bcs) [?]")
    print("\n## Распределение CR врагов во всех лесных областях [F]\n| CR | штук |\n|---|---|")
    for c, n in sorted(allcr.items()): print(f"| {c} | {n} |")
    print("\n## Типы существ в лесных областях (имя, CR, сколько раз) [F]\n| имя | CRE | CR | HP | раз | области |\n|---|---|---|---|---|---|")
    ph = ",".join("?" * len(areas))
    for r in db.execute(f"select coalesce(n.name,''), v.cre, v.cr, v.hp, count(*), group_concat(distinct v.area) from v_actor v left join e.cre_name n on upper(n.resref)=v.cre where v.area in ({ph}) and v.ea>200 and v.hp<900 group by v.cre order by v.cr desc, 5 desc limit 40", areas):
        print("| " + " | ".join(map(str, r)) + " |")
    if a.cr:
        print(f"\n## Вписывается ли CR {a.cr} [I]\nМонстр CR {a.cr} даст {B.xp(a.cr)} XP на партию ({"обычная сложность [I]" if B.XP_OFF==0 else "HoF, CR+10 [V]"}).")
        print("Похожие по CR существа вне леса: " + ", ".join(f"{r[0]}({r[1]}, CR{r[2]})" for r in db.execute("select cre,max(coalesce(n.name,'')),cr from v_actor v left join e.cre_name n on upper(n.resref)=v.cre where ea>200 and hp<900 and cr between ? and ? group by cre limit 12", (a.cr-1, a.cr+1))))
    print("\nXP посчитан для: %s [I].\nЧто менять и что это затронет в конкретной области: forest --area ARxxxx [--cre RESREF]" % ("обычной сложности" if B.XP_OFF == 0 else "Heart of Fury (CR+10); обычная сложность - ключ --normal перед forest"))
    print("Не включено: растительность/звуки/освещение области, расписание спавна по времени, проверка в игре.")
