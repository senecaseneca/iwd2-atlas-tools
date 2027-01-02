#!/usr/bin/env python3
# atlas_build.py: read-only сборщик CRE V2.2 (IWD2) в atlas_cre.db + пакет «босс в области».
# Смещения: IESDP cre_v2.2 [F]; формула XP: iwd2-re CInfGame::ShareXP (оригинальный exe) [F код, для ReBuild H].
# Запуск:
#   py atlas_build.py build --src <папка с CRE/2DA> --out atlas_cre.db
#   py atlas_build.py boss  --db atlas_cre.db --ext atlas_ext.db --links atlas_links.db --area AR6050 --cr 22 > boss_pack.md
import os, argparse, sqlite3, struct, sys, collections, difflib

CLS = ["Barbarian","Bard","Cleric","Druid","Fighter","Monk","Paladin","Ranger","Rogue","Sorcerer","Wizard"]
SC = ["BRD","CLR","DRD","PAL","RGR","SOR","WIZ"]   # порядок классов в таблице заклинаний
EA_EVIL = 200   # EVILCUTOFF [H: значение из iwd2-re, проверить]

def read2da(path):
    rows = [l.rstrip("\r\n").split() for l in open(path, encoding="cp1251", errors="replace")]
    rows = [r for r in rows if r]
    hdr = rows[2]
    return hdr, {r[0]: r[1:] for r in rows[3:]}

def res8(b, o): return b[o:o+8].split(b"\0")[0].decode("ascii", "replace")

SCHEMA = """
    create table meta(k text, v text);
    create table cre(resref text primary key, flags int, xp14 int, xp18 int, gold int, hp int, ac int, bab int, attacks int,
      fort int, refl int, will int, cr int, total_lvl int, str int, int_ int, wis int, dex int, con int, cha int,
      ea int, general int, race int, class int, specific int, sex int, align int, kit int, anim int, dialog text, scr_override text,
      scr_combat text, n_items int, n_eff int, kill_xp_party int, sha1 text);
    create table cre_resist(resref text, kind text, val int);
    create table cre_class(resref text, class text, lvl int);
    create table cre_script(resref text, slot text, off int, script text);
    create table cre_var(resref text primary key, death1 text, death2 text, death3 text, f_dead int, f_kill int);
    create table cre_spell(resref text, kind text, cls text, lvl int, idx int, spell text, mem int, rem int, ok int);
    create table cre_item(resref text, slot int, item text, c1 int, c2 int, c3 int, flags int);
    create table cre_item_orphan(resref text, item text, c1 int, c2 int, c3 int, flags int);
    create table cre_effect(resref text, opcode int, target int, power int, p1 int, p2 int, timing int, duration int, resource text);
    create table cre_feat(resref text, feat int, count int);
    create index i_cs on cre_spell(spell); create index i_ci on cre_item(item); create index i_ce on cre_effect(opcode); create index i_cf on cre_feat(feat);
    """

# Ранг черты в файле CRE. 26 черт движка со своим байтом счётчика (iwd2r CGameSprite::GetFeatValue; IESDP cre_v2.2) [F];
# прочие черты id<=74 -- ранг 1, кроме тех, у кого в B3FEATEX задан FEAT_COUNT_OFFSET (смещение в CGameSprite, в файле = смещение - 0x59C);
# черты IEex id 75..111 -- байт 0x1F3+(id-75), id>=112 -- 0x308+(id-112) (IEex_Core_State.lua IEex_GetSpriteFeatCount) [F код].
FEAT_COUNT_BYTE = {39: 0x1D8, 53: 0x1D9, 55: 0x1DA, 38: 0x1DB, 54: 0x1DC, 40: 0x1DD, 44: 0x1DE, 42: 0x1DF, 56: 0x1E0, 41: 0x1E1, 43: 0x1E2,
                   57: 0x1E3, 69: 0x1E4, 4: 0x1E5, 8: 0x1E6, 3: 0x1E7, 60: 0x1E8, 61: 0x1E9, 62: 0x1EA, 63: 0x1EB, 64: 0x1EC, 20: 0x1ED,
                   21: 0x1EE, 22: 0x1EF, 23: 0x1F0, 18: 0x1F1}

def cre_feats(b, exoff):
    """[(id черты, ранг)] по битам 0x1C0..0x1CF; ранг -- как его вернул бы движок/IEex (0 возможен: бит есть, байт пуст)."""
    bits = int.from_bytes(b[0x1C0:0x1D0], "little"); out = []
    for f in range(128):
        if not bits >> f & 1: continue
        if f >= 75: o = 0x1F3 + f - 75 if f < 112 else 0x308 + f - 112; n = b[o] if o < len(b) else 0
        elif f in FEAT_COUNT_BYTE: n = b[FEAT_COUNT_BYTE[f]]
        elif f in exoff and exoff[f] < len(b): n = max(1, struct.unpack_from("<b", b, exoff[f])[0])
        else: n = 1
        out.append((f, n))
    return out

def feat_ex_offsets(src):
    """{id: смещение в файле CRE} из B3FEATEX.2DA (FEAT_COUNT_OFFSET > 0); {} без таблицы."""
    p = next((os.path.join(src, f) for f in os.listdir(src) if f.upper() == "B3FEATEX.2DA"), None)
    if not p: return {}
    hdr, rows = read2da(p)
    i, j = hdr.index("ID"), hdr.index("FEAT_COUNT_OFFSET")
    return {int(r[i]): int(r[j]) - 0x59C for r in rows.values() if len(r) > j and r[j].isdigit() and int(r[j]) > 0}

def load_ctx(src):
    lists = {}
    for n, key in (("LISTSPLL","spll"),("LISTINNT","innt"),("LISTSONG","song"),("LISTSHAP","shap")):
        p = next((os.path.join(src,f) for f in os.listdir(src) if f.upper()==n+".2DA"), None)
        lists[key] = read2da(p) if p else None
    mon = next((os.path.join(src,f) for f in os.listdir(src) if f.upper()=="MONCRATE.2DA"), None)
    moncol = read2da(mon)[1] if mon else None
    miss = [k for k, v in lists.items() if v is None] + ([] if mon else ["moncrate"])
    if miss: print("ВНИМАНИЕ: в %s нет 2DA для: %s - имена заклинаний/XP-колонка будут пустыми (укажите --ctx на папку с 2DA, обычно override)" % (src, ", ".join(miss)), file=sys.stderr)
    return lists, moncol, feat_ex_offsets(src)

def ingest(db, ctx, r, b):
    """Разобрать один CRE и записать строки; вернуть False, если не CRE V2.2."""
    lists, moncol, exoff = ctx
    import hashlib
    if b[:8] != b"CRE V2.2":  return False
    u = lambda o: struct.unpack_from("<I", b, o)[0]
    w = lambda o: struct.unpack_from("<H", b, o)[0]
    cr = b[0x25A]
    kill = None
    if moncol and cr:
        row0 = next(iter(moncol.values())); kill = int(row0[cr-1]) // 2 if cr-1 < len(row0) else None  # строка 1; в этой установке строки одинаковы [F]
    db.execute("insert into cre values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        r, u(0x10), u(0x14), u(0x18), u(0x1C), w(0x26), struct.unpack_from("<h", b, 0x46)[0], b[0x50], b[0x51],
        b[0x52], b[0x53], b[0x54], cr, b[0x8A], b[0x266], b[0x267], b[0x268], b[0x269], b[0x26A], b[0x26B],
        b[0x384], b[0x385], b[0x386], b[0x387], b[0x388], b[0x389], b[0x38F], u(0x270), u(0x28), res8(b,0x626), res8(b,0x274),
        res8(b,0x284), u(0x61A), u(0x622), kill, hashlib.sha1(b).hexdigest()))
    # имя скрипта, death variable, kill variables и флаги (как в legacy 52_parse_cre.py, смещения по iwd2r) [I]
    s32 = lambda o: b[o:o+32].split(b"\0")[0].decode("cp1251", errors="replace")
    db.execute("insert into cre_var values(?,?,?,?,?,?)", (r, s32(0x394), s32(0x2AA), s32(0x2CA), b[0x29D], b[0x29E]))
    # все слоты скриптов CRE V2.2; названия special2/special3 — как в legacy 52_parse_cre.py, у IESDP на этих смещениях опечатки [?]; 0x274/0x284/0x294/0x1AC/0x1B4 однозначны
    for off, slot in ((0x274, "override"), (0x27C, "special2"), (0x284, "combat"), (0x28C, "special3"), (0x294, "movement"), (0x1AC, "team"), (0x1B4, "special1")):
        v = res8(b, off).upper()
        if v and v != "NONE": db.execute("insert into cre_script values(?,?,?,?)", (r, slot, off, v))
    for i, n in enumerate(["fire","cold","elec","acid","magic","mfire","mcold","slash","crush","pierce","missile","mdmg"]):
        if b[0x55+i]: db.execute("insert into cre_resist values(?,?,?)", (r, n, b[0x55+i]-256 if b[0x55+i]>127 else b[0x55+i]))
    for i, n in enumerate(CLS):
        if b[0x8B+i]: db.execute("insert into cre_class values(?,?,?)", (r, n, b[0x8B+i]))
    db.executemany("insert into cre_feat values(?,?,?)", [(r, f, n) for f, n in cre_feats(b, exoff)])
    # заклинания: 7 классов × 9 уровней, записи по 16 байт (индекс, подготовлено, осталось, ?)
    for i in range(63):
        off, cnt = u(0x3BA+4*i), u(0x4B6+4*i)
        for k in range(cnt):
            idx, mem, rem = struct.unpack_from("<III", b, off+16*k)
            cls, lvl = SC[i//9], i % 9 + 1
            L = lists["spll"]; ok = 0; sp = None
            if L and str(idx) in L[1]:
                row = L[1][str(idx)]; sp = row[-1]
                ok = 1 if row[SC.index(cls)] == str(lvl) else 0
            db.execute("insert into cre_spell values(?,?,?,?,?,?,?,?,?)", (r,"known",cls,lvl,idx,sp,mem,rem,ok))
    for kind, (po, pc), key in (("innate",(0x5FA,0x5FE),"innt"),("song",(0x602,0x606),"song"),("shape",(0x60A,0x60E),"shap")):
        off, cnt = u(po), u(pc)
        for k in range(cnt):
            idx, mem, rem = struct.unpack_from("<III", b, off+16*k)
            L = lists[key]; sp = L[1][str(idx)][-1] if L and str(idx) in L[1] else None
            db.execute("insert into cre_spell values(?,?,?,?,?,?,?,?,?)", (r,kind,None,None,idx,sp,mem,rem,1 if sp else 0))
    io, ic = u(0x616), u(0x61A)
    # Таблица слотов - 52 слова: 0..49 ссылаются на записи предметов, 50 и 51 - выбранное оружие и его способность
    # (IESDP cre_v2.2, iwd2r CCreatureFileEquipment). Запись без ссылки движок при загрузке не читает
    # (CGameSpriteEquipment::Unmarshal) - она идёт в cre_item_orphan.
    refs = collections.defaultdict(list)
    for s, k in enumerate(struct.unpack_from("<50H", b, u(0x612))):
        if k != 0xFFFF: refs[k].append(s)
    for k in range(ic):
        it = res8(b, io+20*k); c1, c2, c3 = struct.unpack_from("<3H", b, io+20*k+10); fl = u(io+20*k+16)
        if not it: continue
        for s in refs.get(k, ()): db.execute("insert into cre_item values(?,?,?,?,?,?,?)", (r, s, it, c1, c2, c3, fl))
        if k not in refs: db.execute("insert into cre_item_orphan values(?,?,?,?,?,?)", (r, it, c1, c2, c3, fl))
    eo, ec = u(0x61E), u(0x622)
    for k in range(ec):
        p = eo + 264*k
        if b[p:p+8] != b"EFF V2.0": pass
        op, tg, pw, p1, p2, tm, du = struct.unpack_from("<7i", b, p+8)
        db.execute("insert into cre_effect values(?,?,?,?,?,?,?,?,?)", (r, op, tg, pw, p1, p2, tm, du, res8(b, p+0x28)))
    return True

def build(src, out, ctx_dir=None):
    if os.path.exists(out): os.remove(out)
    db = sqlite3.connect(out); db.executescript(SCHEMA)
    ctx = load_ctx(ctx_dir or src); stats = collections.Counter()
    for f in sorted(os.listdir(src)):
        if not f.upper().endswith(".CRE"): continue
        ok = ingest(db, ctx, f[:-4].upper(), open(os.path.join(src, f), "rb").read())
        stats["cre" if ok else "not_v22"] += 1
    db.execute("insert into meta values('src',?)", (src,)); db.commit()
    print(dict(stats))
    for q in ("select count(*), sum(ok) from cre_spell where kind='known'", "select kind,count(*),sum(ok) from cre_spell group by kind",
              "select count(*) from cre_item", "select count(*) from cre_item_orphan", "select count(*) from cre_effect", "select count(*), count(distinct resref) from cre_feat"):
        print(q, db.execute(q).fetchall())

XP_OFF = 10  # HoF: CR+10 [V, finding_kill_xp_hof_2026-12-18]; 0 = обычная сложность [I]
def xp(cr):
    """Пул XP партии за убийство: 35*(CR+OFF); CR 0 -> 0 [F код iwd2-re, V на HoF]. Делится поровну на живых; штраф мультикласса режет долю."""
    return 35 * (cr + XP_OFF) if cr else 0

# Смысл Lua-функций IEex (опкод 500): реестр E7
LUA_NOTE = {
    "MEAPRBON": "пересчёт SR/APR/крит-иммунитета/AC/скорости/Finesse (E7) [F, прочитано]",
    "MESETAPR": "задаёт APR (флаг 0x10000 — финальный) [F, читается в MEAPRBON]",
    "MECRITIM": "крит-иммунитет +1/−1 [F, читается в MEAPRBON]",
    "MESAFESP": "отмена заклинания по «безопасному уровню» (spell state 235) [F, прочитано]",
    "MESPLPR2": "условная защита от спелла по типу цели (раса/animation/мировоззрение) [F, прочитано]",
    "MEHEALIN": "лечение: итог опкод 17; зависит от статов/бонусов источника, нежить — урон (E7) [F, прочитано]",
    "MESPLPRT": "защита от эффекта по типу (опкод/раса/state/стат) → отмена 290/206 [F, прочитано]",
    "MESPLSAV": "считает бонус спасброска и применяет опкод 402 [F, прочитано]",
    "MEONCAST": "запись баффов при касте [F, прочитано частично]",
    "EXDAMAGE": "урон с бонусом стата/спас-бонусом [F, прочитано частично]",
    "EXMETALV": "метамагия [F, прочитано частично]",
}

def cre_view(db):
    """temp view v_cre (замена legacy l.link_cre): cre + cre_script + cre_var; без cre_var (старая atlas_cre.db) -- из l.link_cre."""
    cols = "dialog scr_override scr_combat scr_special1".split()
    var = "death1 death2 death3 f_dead f_kill".split()
    if not db.execute("select 1 from main.sqlite_master where name='cre_var'").fetchone():
        db.execute("create temp view v_cre as select upper(resref) resref, %s, %s from l.link_cre" % (
            ", ".join("case upper(%s) when 'NONE' then '' else upper(%s) end %s" % (c, c, c) for c in cols), ", ".join(var)))
        return
    slot = lambda s: "coalesce((select script from main.cre_script s where s.resref=c.resref and s.slot='%s'),'') scr_%s" % (s, s)
    db.execute("create temp view v_cre as select c.resref resref, case upper(c.dialog) when 'NONE' then '' else upper(c.dialog) end dialog, %s, %s "
               "from main.cre c left join main.cre_var v on v.resref=c.resref" % (", ".join(map(slot, ("override", "combat", "special1"))), ", ".join("v." + c for c in var)))

def rt_view(db, d):
    """temp-таблица v_rt(tbl,row,col,item): строки случайной добычи из atlas_2da.db (вместо legacy link_rt_rows, правила 75_rt_resolve.py).
    Без atlas_2da.db -- копия legacy-таблицы."""
    have = {x[1] for x in db.execute("pragma database_list")}
    f = os.path.join(d, "atlas_2da.db")
    if "g" not in have and os.path.isfile(f): db.execute("attach ? as g", (f,)); have.add("g")
    if "g" in have:
        db.execute("create temp table v_rt as select res tbl, upper(row_label) row, col_idx+1 col, val item from g.da_cell "
                   "where res in ('RT_NORM','RT_FURY','RNDTRES') and val<>'*' order by res, row_idx, col_idx")
    else: db.execute("create temp table v_rt as select tbl, row, col, item from v_rt")
    db.execute("create index temp.i_rt on v_rt(upper(row))"); db.execute("create index temp.i_rti on v_rt(upper(item))")

def var_views(db, d):
    """temp-таблицы v_sv (переменные в скриптах), v_vu (все читатели/писатели), v_vr (статусы) из atlas_bcs/atlas_dlg/atlas_cre/atlas_are
    вместо legacy link_script_var / link_var_usage / link_var_registry (правила -- как в 59_engine_writers.py и 61_var_registry.py).
    Нужны: v_cre (cre_view), базы в папке d. Без них -- копии legacy-таблиц из l. Возвращает True, если источник новый."""
    have = {x[1] for x in db.execute("pragma database_list")}
    files = {"k": "atlas_bcs.db", "d": "atlas_dlg.db", "r": "atlas_are.db", "g": "atlas_2da.db", "u": "atlas_lua.db"}
    for al, n in files.items():
        f = os.path.join(d, n)
        if al not in have and os.path.isfile(f): db.execute("attach ? as %s" % al, (f,)); have.add(al)
    new = {"k", "d", "r"} <= have and db.execute("select 1 from main.sqlite_master where name='cre_var'").fetchone()
    if not new:
        db.execute("create temp table v_sv as select upper(script) script, var, scope, access from l.link_script_var")
        db.execute("create temp table v_vu as select upper(var) var, src_type, src, access, fn, n from l.link_var_usage")
        db.execute("create temp table v_vr as select upper(var) var, status, readers, writers from l.link_var_registry")
        return False
    U = lambda x: (x or "").strip().upper()
    agg, sv = collections.Counter(), set()
    for st, tbl in (("script", "k.bcs_ref"), ("dlg", "d.dlg_ref")):
        for res, fn, kind, val, extra in db.execute("select upper(res), fn, kind, val, extra from %s where kind in ('var_read','var_write','timer')" % tbl):
            var = U(val)
            if not var: continue
            acc = "write" if kind == "var_write" or (kind == "timer" and fn.startswith("Set")) else "read"
            agg[(var, st, res, acc, fn)] += 1
            if st == "script": sv.add((res, var, U(extra), acc))
    # писатели движка при смерти существа [F код T3; см. 59_engine_writers.py]
    placed = collections.defaultdict(list)
    for area, name, cre in db.execute("select area, name, cre from r.are_actor where cre<>''"): placed[U(cre)].append((area, U(name)))
    for res, sn, d2, d3, fd in db.execute("select resref, death1, death2, death3, f_dead from v_cre").fetchall():
        res = U(res)
        if U(d2): agg[(U(d2), "cre", res, "write", "death_var")] += 1
        for part in U(d3).split(":"):
            if part: agg[(part, "cre", res, "write", "kill_var")] += 1
        if fd and res in placed:
            for area, name in placed[res]:
                if name: agg[(name + "_DEAD", "are_actor", "%s:%s" % (area, res), "write", "flag_dead_actor_name")] += 1
        elif fd and U(sn): agg[(U(sn) + "_DEAD", "cre", res, "write", "flag_dead_script_name_unplaced")] += 1
    db.execute("create temp table v_sv(script text, var text, scope text, access text)")
    db.executemany("insert into v_sv values(?,?,?,?)", sorted(sv))
    db.execute("create temp table v_vu(var text, src_type text, src text, access text, fn text, n int)")
    db.executemany("insert into v_vu values(?,?,?,?,?,?)", [(*k, n) for k, n in agg.items()])
    db.execute("create index temp.i_vu on v_vu(var)"); db.execute("create index temp.i_sv on v_sv(script)")
    rd, wr = collections.defaultdict(set), collections.defaultdict(set)
    for (var, t, src, acc, fn) in agg: (wr if acc == "write" else rd)[var].add((t, src))
    used = {U(x) for (x,) in db.execute("select case when upper(a.dialog) not in ('','NONE') then a.dialog else c.dialog end from r.are_actor a left join main.cre c on c.resref=upper(a.cre)")}
    used |= {U(x) for (x,) in db.execute("select dialog from main.cre")}
    tokens = set()  # имя встречается в 2DA/Lua: пишет таблица или IEex
    if "g" in have: tokens = {U(x) for (x,) in db.execute("select distinct val from g.da_cell")}
    if "u" in have and db.execute("select 1 from u.sqlite_master where name='lua_token'").fetchone():
        tokens |= {x for (x,) in db.execute("select token from u.lua_token")}
    ENG = lambda v: v.endswith("_VISITED") or v.endswith("_REVEALED") or (v.startswith("KILL_") and v.endswith("_CNT")) or (v.startswith("TEAM_") and v.endswith("_ENEMY"))
    names = sorted(wr); out = []
    for v in sorted(set(rd) | set(wr)):
        R, W = rd.get(v, set()), wr.get(v, set())
        main_w = [x for x in W if x[0] in ("script", "dlg")]
        if R and main_w: status = "ok"
        elif R and W: status = "engine_writer_only"
        elif R and ENG(v): status = "engine_name"
        elif R and v in tokens: status = "lua_or_table"
        elif R:
            if difflib.get_close_matches(v, names, n=1, cutoff=0.85): status = "typo_candidate"
            elif all(t == "dlg" and s_ not in used for t, s_ in R): status = "dead_content"
            else: status = "orphan_reader"
        else: status = "write_only"
        out.append((v, status, ";".join(sorted("%s:%s" % x for x in R)), ";".join(sorted("%s:%s" % x for x in main_w))))
    db.execute("create temp table v_vr(var text primary key, status text, readers text, writers text)")
    db.executemany("insert into v_vr values(?,?,?,?)", out)
    return True

def boss(a):
    global XP_OFF
    if getattr(a, "normal", False): XP_OFF = 0
    db = sqlite3.connect(a.db); db.create_function("xp", 1, xp); db.execute("attach ? as e", (a.ext,))
    if os.path.isfile(a.links): db.execute("attach ? as l", (a.links,))  # legacy: только запасной путь
    cre_view(db)
    _rp = os.path.join(os.path.dirname(os.path.abspath(a.ext)), "atlas_are.db")
    if os.path.isfile(_rp):  # свой разбор ARE вместо legacy link_are_actor
        db.execute("attach ? as r", (_rp,))
        db.execute("create temp view v_aa as select area, cre from r.are_actor")
        db.execute("create temp view v_ascr as select area, script from r.are_script where src in ('actor','region','door','container')")
        db.execute("create temp view v_dlgplace as select a.area, case when upper(a.dialog) not in ('','NONE') then upper(a.dialog) else upper(c.dialog) end dlg "
                   "from r.are_actor a left join main.cre c on c.resref=upper(a.cre)")
    else:
        db.execute("create temp view v_aa as select area, cre from l.link_are_actor")
        db.execute("create temp view v_ascr " + " union all ".join("as select area, scr_%s script from l.link_are_actor" % x if i == 0 else "select area, scr_%s from l.link_are_actor" % x
                   for i, x in enumerate(("override","special3","special2","combat","movement","team","special1"))))
        db.execute("create temp view v_dlgplace as select area, dlg from l.link_dlg_place")
    _bp = os.path.join(os.path.dirname(os.path.abspath(a.ext)), "atlas_bif.db"); HAS_BIF = os.path.isfile(_bp)
    if HAS_BIF: db.execute("attach ? as b", (_bp,))
    else: db.execute("attach ':memory:' as b"); db.execute("create table b.bif_res(resref text, ext text, bif text)")
    var_views(db, os.path.dirname(os.path.abspath(a.ext))); rt_view(db, os.path.dirname(os.path.abspath(a.ext)))
    A = a.area.upper(); cr = a.cr
    print(f"# Пакет «босс в {A}» (CR цели {cr})\n\nМетки: [F] файл (override), [I] вывод, [H] гипотеза. Формула XP: пул = 35×(CR+10) на HoF [V], 35×CR на обычной [I]; делится поровну на живых, мультикласс-штраф режет долю.\n")
    print("## Область")
    cols = [x[1] for x in db.execute("pragma e.table_info(are)")]
    for r in db.execute("select * from e.are where upper(area)=?", (A,)): print("ARE [F]:", dict(zip(cols, r)))
    print("\n## Существа в области (актёры ARE)")
    print("| CRE | имя | EA | CR | HP | AC | уровень | XP на партию [I] | 0x14 |\n|---|---|---|---|---|---|---|---|---|")
    rows = db.execute("""select upper(a.cre), coalesce(n.name,''), c.ea, c.cr, c.hp, c.ac, c.total_lvl, xp(c.cr), c.xp14, count(*)
        from v_aa a join cre c on c.resref=upper(a.cre) left join e.cre_name n on upper(n.resref)=c.resref
        where upper(a.area)=? group by 1 order by c.cr desc""", (A,)).fetchall()
    tech = [r for r in rows if not r[1]]
    for r in rows:
        if r[1]: print("| " + " | ".join(str(x) for x in r[:9]) + " |")
    if tech: print("\nТехнические существа (без имени, в XP и балансе не учтены) [I]: " + ", ".join(f"{r[0]} (EA {r[2]}, HP {r[4]}, ×{r[9]})" for r in tech))
    print(f"\n## Похожие враги (EA>{EA_EVIL}, CR {cr-2}..{cr+2}, с именем, не технические)")
    print("| CRE | имя | CR | HP | AC | классы | где стоит | предметов | заклинаний |\n|---|---|---|---|---|---|---|---|---|")
    for r in db.execute(f"""select c.resref, n.name, c.cr, c.hp, c.ac,
        (select group_concat(class||' '||lvl) from cre_class k where k.resref=c.resref),
        (select group_concat(distinct upper(area)) from v_aa a where upper(a.cre)=c.resref),
        c.n_items, (select count(*) from cre_spell s where s.resref=c.resref)
        from cre c join e.cre_name n on upper(n.resref)=c.resref
        where c.ea>{EA_EVIL} and c.cr between ? and ? and c.hp<900 and n.name<>'' order by abs(c.cr-?), c.hp limit 25""", (cr-2, cr+2, cr)).fetchall():
        print("| " + " | ".join(str(x) for x in r) + " |")
    print("\n## Баланс: XP на партию по CR в этой области [I]")
    print("| CR | сколько врагов | XP одного |\n|---|---|---|")
    for r in db.execute("""select c.cr, count(*), xp(c.cr) from v_aa a join cre c on c.resref=upper(a.cre) where upper(a.area)=? and c.ea>200 and exists(select 1 from e.cre_name n where upper(n.resref)=c.resref and n.name<>'') group by c.cr""", (A,)): print("|", " | ".join(map(str, r)), "|")
    print(f"\nНовый босс CR {cr} даст {xp(cr)} XP на партию ({'обычная сложность [I]' if XP_OFF==0 else 'HoF, CR+10 [V]'}). Сумма XP врагов области: ", db.execute("select sum(xp(c.cr)) from v_aa a join cre c on c.resref=upper(a.cre) where upper(a.area)=? and c.ea>200 and exists(select 1 from e.cre_name n where upper(n.resref)=c.resref and n.name<>'')", (A,)).fetchone()[0])

    ref = (a.ref or "").upper()
    if not ref:
        r0 = db.execute("select c.resref from v_aa a join cre c on c.resref=upper(a.cre) where upper(a.area)=? and c.ea>200 and exists(select 1 from e.cre_name n where upper(n.resref)=c.resref and n.name<>'') order by c.cr desc, c.hp desc", (A,)).fetchone()
        ref = r0[0] if r0 else ""
    print(f"\n## Эталон босса: {ref} [F]")
    for r in db.execute("select ea,cr,hp,ac,bab,attacks,fort,refl,will,str,dex,con,xp14,gold,dialog,scr_combat from cre where resref=?", (ref,)): print("поля:", r)
    for r in db.execute("select death2,death3,f_dead,f_kill from v_cre where resref=?", (ref,)): print("death-переменная / kill-переменные / флаги [F]:", r)
    g = db.execute("select gold, xp14, cr, ea from cre where resref=?", (ref,)).fetchone()
    if g:
        pool = xp(g[2]); items_n, items_p = db.execute("select count(*), coalesce(sum(t.price),0) from cre_item i left join e.itm t on upper(t.resref)=upper(i.item) where i.resref=?", (ref,)).fetchone()
        items_ok = db.execute("select count(*) from cre_item i where i.resref=? and (exists(select 1 from e.res x where upper(x.resref)=upper(i.item) and x.ext='.itm') or exists(select 1 from b.bif_res y where y.resref=upper(i.item) and y.ext='ITM'))", (ref,)).fetchone()[0]
        print(f"\n## Награда за убийство {ref} [I]\n- XP: пул {pool} на партию; при 6 живых — {pool//6} на персонажа (остаток по 1 первым); мультикласс-штраф режет долю [V для HoF]. Поле 0x14 = {g[1]} в расчёте не участвует [V].\n- Золото в CRE: {g[0]} [F]. Предметов в слотах: {items_n}, сумма цен {items_p} [F]; с убитого падают те из них, у кого в ITM есть бит Movable [F код].\n- Файл предмета есть в override: {items_ok} из {items_n}. Без файла: {items_n-items_ok} — это, как правило, ключи RT-таблиц, а не «битые» ссылки (см. колонку RT ниже) [F]. Проверено в игре на HoF: у троллей AR5001 лут не выпал, у варваров выпал [V]. Флаги предметов в CRE почти всегда 0 — по ним выпадение не определяется [F].")
    has_fl = db.execute("select count(*) from b.sqlite_master where name='itm_flags'").fetchone()[0]
    fl_sql = "(select flags from b.itm_flags f where f.resref=upper(i.item))" if has_fl else "null"
    RTT = "RT_NORM" if XP_OFF == 0 else "RT_FURY"
    print(f"\n| Предмет в CRE | слот | файл (слой) | флаги ITM | Movable | если ключ RT: → в {RTT} (флаги, Movable) | цена | название |\n|---|---|---|---|---|---|---|---|")
    def _mv(f): return "?" if f is None else ("да" if f & 4 else "нет")
    def _fl(n):
        if not has_fl: return None
        r = db.execute("select flags from b.itm_flags where resref=upper(?)", (n,)).fetchone(); return r[0] if r else None
    for r in db.execute("select i.item, i.slot, case when exists(select 1 from e.res x where upper(x.resref)=upper(i.item) and x.ext='.itm') then 'override' when exists(select 1 from b.bif_res y where y.resref=upper(i.item) and y.ext='ITM') then 'BIF' else 'НЕТ' end, " + fl_sql + ", coalesce(t.price,''), coalesce(t.name,'') from cre_item i left join e.itm t on upper(t.resref)=upper(i.item) where i.resref=?", (ref,)).fetchall():
        it, sl, ly, fl, pr, nm = r
        rt = [x[0] for x in db.execute("select distinct item from v_rt where tbl=? and upper(row)=upper(?) order by item", (RTT, it))]
        rts = "; ".join(f"{x} ({('0x%x' % _fl(x)) if _fl(x) is not None else '?'}, {_mv(_fl(x))})" if x != "No_Drop" else "No_Drop" for x in rt)
        print("|", it, "|", sl, "|", ly, "|", ("0x%x" % fl) if fl is not None else "", "|", _mv(fl), "|", rts, "|", pr, "|", nm, "|")
    # --- вероятности: золото MISC07 и распределение по столбцам RT ---
    print("\n### Ожидаемая добыча (вероятности) [I]")
    for g1, g2, gq in db.execute("select c1, c2, count(*) from cre_item where resref=? and upper(item)='MISC07' group by c1, c2", (ref,)):
        print(f"- Золото (MISC07 ×{gq}): диапазон {min(g1, g2)}..{max(g1, g2)} монет за стопку (c1={g1}, c2={g2}); " + ("Наблюдения (4 убийства): 130, 75, 128, 110 [V]. " if ref == "60SASHKA" else "") + "Выбор значения внутри диапазона — случайный [H]; диапазон = между c1 и c2 в любом порядке [H].")
    for (it,) in db.execute("select distinct item from cre_item where resref=?", (ref,)).fetchall():
        cols = [x[0] for x in db.execute("select item from v_rt where tbl=? and upper(row)=upper(?) order by col", (RTT, it))]
        if len(cols) < 2: continue
        n = len(cols); nd = sum(1 for x in cols if x in ("No_Drop", "UP")); cats = collections.Counter(x for x in cols if x not in ("No_Drop", "UP", "EOL"))
        print(f"- Ключ {it} ({RTT}, {n} столбцов): без предмета {nd} ({nd * 100 // n}%), категории: " + ", ".join(f"{k}×{v}" for k, v in cats.most_common(12)) + ". Как выбирается столбец — равновероятно [H] (4 наблюдения: свиток, арбалет, топор, ничего).")
    print("\nКлюч RT = строка таблицы RT_NORM/RT_FURY/RNDTRES: предмет в CRE — не настоящий предмет, а ключ; на HoF берётся значение из RT_FURY, на обычной — из RT_NORM; «No_Drop» = ничего. Где и когда подстановка происходит (при создании существа, IEex/Lua) [?]. Для 50TROSN/50BARW2: 124 из 143 «безфайловых» предметов базы — такие ключи [F].")
    print("\nПравило [H]: выпадает предмет с битом Movable (0x04) в ITM, после подстановки RT-ключа; согласуется с наблюдениями в игре HoF (тролли: все подставленные предметы без Movable — не выпали; варвары — выпали), не доказано. «?» = флаги не загружены (us_itm_flags.py) или предмета нет.")
    print("\nСпеллы/умения:", [r for r in db.execute("select kind, spell from cre_spell where resref=?", (ref,))])
    import us_ref_query
    opref, ops = us_ref_query.Ref(os.path.dirname(a.db)), set()   # расшифровка номеров опкодов, напечатанных компактно
    if a.spl:
        db.execute("attach ? as s", (a.spl,))
        print("\n### Заклинания и умения: что делают [F, SPL override]\n| SPL | название | ур. | опкоды эффектов (опкод:p1) |\n|---|---|---|---|")
        for (sp,) in db.execute("select distinct spell from cre_spell where resref=? and spell is not null", (ref,)).fetchall():
            m = db.execute("select name, level from s.spl where resref=?", (sp,)).fetchone() or ("?", "?")
            ef = db.execute("select opcode,p1,resource from s.spl_effect where resref=? order by grp desc, ab, seq limit 12", (sp,)).fetchall()
            ops.update(x[0] for x in ef)
            print(f"| {sp} | {m[0]} | {m[1]} | " + ", ".join(f"{o}:{p}" + (f">{r_}" if r_ else "") for o, p, r_ in ef) + " |")
        print("\n### Эффекты применения предметов босса [F, ITM]")
        for (it,) in db.execute("select item from cre_item where resref=?", (ref,)).fetchall():
            ef = db.execute("select ab,opcode,p1,p2,duration,dice_thrown,dice_sides,resource from e.itm_effect where upper(resref)=upper(?) and grp='ability' order by ab,seq limit 8", (it,)).fetchall()
            ops.update(x[1] for x in ef)
            if ef: print(f"- {it}: " + "; ".join(f"ab{x[0]} op{x[1]} p1={x[2]} {x[5]}d{x[6]}" + (f" >{x[7]}" if x[7] else "") for x in ef))
    print("Сопротивления (знаковые; ≥128 в старой базе пересчитаны) [F]:", [(k, v-256 if v>127 else v) for k, v in db.execute("select kind,val from cre_resist where resref=?", (ref,))])
    own = db.execute("select opcode,p1,p2,resource from cre_effect where resref=?", (ref,)).fetchall()
    print("Встроенные эффекты (opcode, p1, p2, resource):", own)
    ops.update(x[0] for x in own)
    if opref.legend(ops): print("\nОпкоды выше [пометки по коду движка, F код]: " + "; ".join(opref.legend(ops)))
    def lua_rows(rows):
        out = {}
        for r_ in rows:
            if r_: out[r_] = out.get(r_, 0) + 1
        return out
    print("\n### Lua-эффекты (опкод 500 → функция IEex) [F]; смысл — реестр E7")
    lr = lua_rows([r[0] for r in db.execute("select resource from cre_effect where resref=? and opcode=500", (ref,))])
    if not lr: print("- в CRE опкода 500 нет")
    for fn, n in sorted(lr.items()):
        print(f"- CRE: `{fn}` ×{n} — " + LUA_NOTE.get(fn, "функция не прочитана [?]"))
    if a.spl:
        for (sp,) in db.execute("select distinct spell from cre_spell where resref=? and spell is not null", (ref,)).fetchall():
            for fn, n in sorted(lua_rows([r[0] for r in db.execute("select resource from s.spl_effect where resref=? and opcode=500", (sp,))]).items()):
                if fn in ("EXMETALV", "MEONCAST"): continue  # служебные обёртки на каждом спелле (шум)
                print(f"- SPL {sp}: `{fn}` ×{n} — " + LUA_NOTE.get(fn, "функция не прочитана [?]"))
    print("\n## Скрипты и переменные области (слой связей) [F]")
    scr = set()
    scr |= {x.upper() for (x,) in db.execute("select script from v_ascr where upper(area)=?", (A,)) if x}
    scr.add(A)
    for r in db.execute("select scr_override,scr_combat from cre where resref in (select upper(cre) from v_aa where upper(area)=?)", (A,)):
        scr |= {x.upper() for x in r if x}
    print("Скрипты (", len(scr), "):", ", ".join(sorted(scr)))
    print("\n| Переменная | scope | доступ | скрипты области | статус | читателей/писателей (всего в игре) |\n|---|---|---|---|---|---|")
    agg = {}
    for sc in sorted(scr - {"NONE"}):
        for var, scope, acc in db.execute("select var,scope,access from v_sv where script=?", (sc,)):
            e_ = agg.setdefault((var, scope), [set(), set()]); e_[0].add(acc); e_[1].add(sc)
    for (var, scope), (acc, scs) in sorted(agg.items(), key=lambda x: (x[0][1] != "MYAREA", x[0][1], x[0][0])):
        g = db.execute("select status, readers, writers from v_vr where var=upper(?)", (var,)).fetchone() or ("?", "", "")
        nr = len([x for x in g[1].split(";") if x]); nw = len([x for x in g[2].split(";") if x])
        print(f"| {var} | {scope} | {'/'.join(sorted(acc))} | {', '.join(sorted(scs))[:50]} | {g[0]} | {nr}/{nw} |")
    print("\nПеременные смерти существ области и кто их читает:")
    for r in db.execute("select distinct k.death2 from v_cre k where upper(k.resref) in (select upper(cre) from v_aa where upper(area)=?) and k.death2 not in ('','None')", (A,)):
        g = db.execute("select status,readers,writers from v_vr where var=upper(?)", (r[0],)).fetchone()
        print("-", r[0], g and (g[0], g[1][:120], g[2][:120]))  # показ обрезан, счётчики выше -- полные
    print("\nДиалоги, привязанные к области:", sorted({r[0] for r in db.execute("select dlg from v_dlgplace where upper(area)=? and dlg not in ('','NONE')", (A,))}))
    print("\n## Добыча: RT-таблицы [F]")
    its = [r[0] for r in db.execute("select item from cre_item where resref=?", (ref,))]
    for it in its:
        rows = db.execute("select tbl,row,count(*) from v_rt where upper(item)=upper(?) group by 1,2", (it,)).fetchall()
        if rows: print("-", it, "встречается в RT:", rows[:6])
    print("\nНе включено: проверка в игре, события BCS-условий (разбор блоков), выходы области (таблицы нет).")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); s = ap.add_subparsers(dest="cmd")
    b = s.add_parser("build"); b.add_argument("--src", required=True); b.add_argument("--out", required=True); b.add_argument("--ctx", default=None, help="папка с 2DA (LIST*.2DA, MONCRATE.2DA); по умолчанию --src")
    p = s.add_parser("boss"); [p.add_argument(f"--{x}", required=True) for x in ("db","ext","links","area")]; p.add_argument("--cr", type=int, required=True); p.add_argument("--ref", default=""); p.add_argument("--spl", default=""); p.add_argument("--normal", action="store_true")
    a = ap.parse_args()
    build(a.src, a.out, a.ctx) if a.cmd == "build" else boss(a)
