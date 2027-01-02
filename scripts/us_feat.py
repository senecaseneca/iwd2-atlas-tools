#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ctx.py feat [НОМЕР|ИМЯ|часть названия|new] - черты: список, карточка («что это и кого затронет изменение»), новая черта.

Откуда что: FEATS.2DA (названия, кому выдаётся сама) и da_str (тексты TLK); B3FEATS/B3FEATEX (максимум и функции требований IEex);
atlas_lua (тексты функций требований, где Lua читает черту, максимум рангов по умолчанию); engine_feats.tsv (что делает код движка:
прочитано из iwd2r b3c27f3c2, уровень доверия T3, в игре не проверено); atlas_spl/atlas_ext (спеллы FE_*, MEMODFEA);
atlas_bcs/atlas_dlg (AddFeat); atlas_cre (биты черт у существ); atlas_are/atlas_edges (расстановка, отдых, создание скриптами); эффекты спеллов и предметов
(призыв и превращение). Только чтение."""
import collections, os, re, struct, sys, textwrap
import atlas_build as B
import us_xp as X
from us_ref_query import Ref

HERE = os.path.dirname(os.path.abspath(__file__))
LAST_ENGINE = 74                      # 0..74 - черты движка, дальше - IWD2EE (B3FEATS)
CLASSES = ("BBN", "BRD", "CLR", "DRD", "FTR", "MNK", "PAL", "RGR", "ROG", "SOR", "WIZ")
CLASS_RU = dict(zip(CLASSES, ("варвар", "бард", "жрец", "друид", "воин", "монах", "паладин", "рейнджер", "вор", "чародей", "маг")))
RACE_TO = {0x10000: "человеку", 0x10001: "аасимару", 0x10002: "тифлингу", 0x20000: "эльфу", 0x20001: "дроу", 0x20002: "дикому эльфу",
           0x30000: "полуэльфу", 0x40000: "дварфу", 0x40001: "золотому дварфу", 0x40002: "серому дварфу", 0x50000: "лёгконогому халфлингу",
           0x50001: "крепкому халфлингу", 0x50002: "призрачному халфлингу", 0x60000: "гному", 0x60001: "глубинному гному", 0x70000: "полуорку"}
FEATCLAS = dict(zip(CLASSES, ("BARBARIAN", "BARD", "CLERIC", "DRUID", "FIGHTER", "MONK", "PALADIN", "RANGER", "ROGUE", "SORCERER", "WIZARD")))
LEGEND = (  # (что искать в тексте функции, пояснение); смещения CGameSprite = смещение в CRE + 0x59C
    (r"0x626\b", "0x626 - суммарный уровень"),
    (r"0x62[7-9A-F]\b|0x63[01]\b", "0x627..0x631 - уровни классов по порядку: BBN BRD CLR DRD FTR MNK PAL RGR ROG SOR WIZ"),
    (r"0x5EC\b", "0x5EC - базовый бонус атаки"),
    (r"0x744\b", "0x744+номер - ранг черты IEex (75..111)"),
    (r"0x75C\b|0x76[048]\b", "0x75C..0x768 - биты черт, по 32 на слово (0x75C: черты 0..31)"),
    (r"0x77[4-9A-F]\b|0x78[0-9A-D]\b", "0x774..0x78D - ранги движковых черт (0x774 MARTIAL_BOW, 0x783 ARMOR_PROF, 0x789 EXTRA_RAGE)"),
    (r"0x7B[4-9A-F]\b|0x7C[0-3]\b", "0x7B4..0x7C3 - навыки по порядку: Alchemy ... Wilderness Lore (0x7B7 Concentration, 0x7BA Hide)"),
    (r"ex_feat_id_offset", "ex_feat_id_offset[featID] - байт ранга из B3FEATEX (FEAT_COUNT_OFFSET)"),
    (r"GetActorBaseStat", "IEex_GetActorBaseStat(…, N): 36 STR, 38 INT, 39 WIS, 40 DEX, 41 CON, 42 CHA (STATS.IDS)"))
SUMMON_OPS = (67, 151, 410, 411)    # эффекты, ресурс которых - существо: призыв, замена; 135 - превращение


def norm(s): return (s or "").casefold().replace("ё", "е")


def wrap(text, ind="  ", width=110):
    out = []
    for para in str(text).replace("\r", "").split("\n"):
        out += textwrap.wrap(para, width, initial_indent=ind, subsequent_indent=ind) or [""]
    return "\n".join(out).rstrip()


def short(items, n):
    return ", ".join(items[:n]) + (" и ещё %d" % (len(items) - n) if len(items) > n else "")


def resref8(a, b):
    """Имя ресурса, записанное IEex в p1 и p2 эффекта (8 байт)."""
    try: return struct.pack("<ii", int(a), int(b)).split(b"\0")[0].decode("ascii").upper()
    except (ValueError, TypeError, struct.error): return ""


class Feats:
    def __init__(self, d):
        da = X.open_db(d, "atlas_2da")

        def table(res):
            rows = collections.OrderedDict()
            for label, cn, v in da.execute("select row_label, col_name, val from da_cell where upper(res)=? order by row_idx, col_idx", (res,)):
                rows.setdefault(label, collections.OrderedDict())[cn] = v
            return rows

        feats = table("FEATS")
        if not feats: sys.exit("СТОП: в atlas_2da.db нет FEATS.2DA")
        self.rows, self.name, self.by_name = {}, {}, {}
        for label, row in feats.items():
            fid = int(row["ID"]); self.rows[fid] = row; self.name[fid] = label; self.by_name[label.upper()] = fid
        self.strs = {}
        if X.has(da, "da_str"):
            for label, cn, sr, text in da.execute("select row_label, col_name, strref, text from da_str where upper(res)='FEATS'"):
                self.strs[(label, cn)] = (sr, text or "")
        by_id = lambda res: {int(r["ID"]): r for r in table(res).values() if str(r.get("ID", "")).isdigit()}
        self.b3, self.ex = by_id("B3FEATS"), by_id("B3FEATEX")
        self.featlvl = {int(k): int(v["FEATS"]) for k, v in table("FEATLVL").items() if k.isdigit()}
        self.featclas = {int(k): v for k, v in table("FEATCLAS").items() if k.isdigit()}

        self.eng = collections.defaultdict(lambda: collections.defaultdict(list))
        with open(os.path.join(HERE, "engine_feats.tsv"), encoding="utf-8") as f:
            for line in f:
                if line.strip() and not line.startswith("#"):
                    i, kind, text = line.rstrip("\n").split("\t", 2)
                    self.eng[int(i)][kind].append(text)

        lua = X.open_db(d, "atlas_lua", False)
        self.lua_ok = X.has(lua, "lua_feat") and X.has(lua, "lua_featmax")
        self.reads, self.src, self.featmax = collections.defaultdict(list), {}, {}
        if self.lua_ok:
            for fid, name, f, ln, func, how in lua.execute("select feat, name, file, line, func, how from lua_feat order by file, line"):
                if fid is None: fid = self.by_name.get((name or "").upper())
                if fid is not None: self.reads[fid].append((f, ln, func or "", how))
            for name, f, ln, body in lua.execute("select name, file, line, body from lua_src order by file, line"):
                self.src[name] = (f, ln, body)      # при двух определениях берётся последнее [I: порядок загрузки не проверен]
            self.featmax = dict(lua.execute("select feat, max from lua_featmax"))
        self.req_funcs = collections.defaultdict(set)     # функция требований -> черты, у которых она записана в 2DA
        for fid in self.rows:
            for fn in self.funcs(fid):
                if fn: self.req_funcs[fn].add(fid)

        cre = X.open_db(d, "atlas_cre")
        self.cre_ok = X.has(cre, "cre_feat")
        self.cre_feat = collections.defaultdict(list)     # черта -> [(CRE, ранг)]
        if self.cre_ok:
            for r, f, n in cre.execute("select resref, feat, count from cre_feat order by resref"):
                self.cre_feat[f].append((r.upper(), n))
        self.cre = {r[0].upper(): (r[1] or 0, r[2] or 0) for r in cre.execute("select resref, ea, hp from cre")}
        ext = X.open_db(d, "atlas_ext", False)
        self.names = {r[0].upper(): r[1] for r in ext.execute("select resref, name from cre_name")} if X.has(ext, "cre_name") else {}
        bcs = X.open_db(d, "atlas_bcs", False)
        cameo = X.cutscene_only(bcs) if bcs else {}
        are = X.open_db(d, "atlas_are", False)
        self.placed = collections.defaultdict(collections.Counter)      # CRE -> {область: копий}
        if are:
            for area, c, name in are.execute("select area, cre, name from are_actor"):
                if c and (name or "").lower() not in cameo: self.placed[c.upper()][area.upper()] += 1
        edges = X.open_db(d, "atlas_edges", False)
        self.spawned, self.rest = collections.defaultdict(set), collections.defaultdict(set)   # CRE -> {скрипт} / {область отдыха}
        if X.has(edges, "edge"):
            for src, role, dst in edges.execute("select src, role, dst from edge where role in ('spawns', 'rest_spawns')"):
                c = dst.split(":", 1)[-1].upper()
                if role == "spawns": self.spawned[c].add(src)
                else: self.rest[c].add(src.split(":", 1)[-1])
        self.lua_words = {t for t, in lua.execute("select token from lua_token")} if X.has(lua, "lua_token") else set()
        self.weidu = None                                               # настройки IEex_WEIDU.lua: ИМЯ -> значение
        if X.has(lua, "lua_setting"):
            found = {k: v for k, v in lua.execute("select key, value from lua_setting where lower(file)='ieex_weidu.lua'")}
            if found: self.weidu = found

        # спеллы FE_<черта>_<ранг>, умения SPIN*, MEMODFEA
        spl = X.open_db(d, "atlas_spl", False)
        self.spl_names, self.fe, self.memod = {}, collections.defaultdict(dict), collections.defaultdict(set)
        if spl:
            self.spl_names = {r[0].upper(): r[1] or "" for r in spl.execute("select resref, name from spl")}
            for res in self.spl_names:
                m = re.match(r"FE_(\d+)_(\d+)$", res)
                if m: self.fe[int(m.group(1))][int(m.group(2))] = (res, [])
            for res, op, p1, p2, rsc in spl.execute("select upper(resref), opcode, p1, p2, upper(coalesce(resource,'')) from spl_effect"
                                                    " where upper(resref) glob 'FE_*' order by resref, ab, seq"):
                m = re.match(r"FE_(\d+)_(\d+)$", res)
                if m and int(m.group(2)) in self.fe.get(int(m.group(1)), {}): self.fe[int(m.group(1))][int(m.group(2))][1].append((op, p1, p2, rsc))
        self.summon = collections.defaultdict(set)                      # CRE -> {спелл или предмет}
        self.forms, self.ieex_forms = collections.defaultdict(set), set()   # форма превращения -> {спелл или предмет}; из них MEPOLYMO
        for db, table_, kind, names in ((spl, "spl_effect", "спелл", self.spl_names),
                                        (ext, "itm_effect", "предмет",
                                         {r[0].upper(): r[1] or "" for r in ext.execute("select resref, name from itm")} if X.has(ext, "itm") else {})):
            if X.has(db, table_):
                for res, p1, fid in db.execute("select upper(resref), p1, special from %s where opcode=500 and upper(resource)='MEMODFEA'" % table_):
                    self.memod[fid].add((kind, res, names.get(res, ""), p1))
                for res, op, cre_ in db.execute("select distinct upper(resref), opcode, upper(resource) from %s where opcode in (%s) and resource!=''"
                                                % (table_, ",".join(map(str, SUMMON_OPS + (135,))))):
                    (self.forms if op == 135 else self.summon)[cre_].add("%s %s" % (kind, res))
                for res, p1, p2 in db.execute("select distinct upper(resref), p1, p2 from %s where opcode=500 and upper(resource)='MEPOLYMO'" % table_):
                    cre_ = resref8(p1, p2)
                    if cre_: self.forms[cre_].add("%s %s" % (kind, res)); self.ieex_forms.add(cre_)
        # AddFeat в скриптах и диалогах
        self.adds = collections.defaultdict(lambda: collections.defaultdict(list))   # черта -> {источник: [кому]}
        if bcs:
            for res, p1, o0, o1 in bcs.execute("select res, p1, o0, o1 from bcs_act where aid=316"):
                self.adds[p1]["bcs:%s" % res].append((o1 or o0 or "?").strip('"'))
        ids = X.open_db(d, "atlas_ids", False)
        ids = {n.upper(): v for v, n in ids.execute("select val, name from ids_sym where upper(res)='FEATS'")} if X.has(ids, "ids_sym") else {}
        dlg = X.open_db(d, "atlas_dlg", False)
        if dlg:
            for res, st, act in dlg.execute("select res, st, act from dlg_trans where act like '%AddFeat(%' order by res, st"):
                for who, what in re.findall(r'AddFeat\(\s*"?(\w+)"?\s*,\s*(\w+)\s*\)', act or ""):
                    fid = int(what) if what.isdigit() else ids.get(what.upper(), self.by_name.get(what.upper()))
                    if fid is not None and who not in self.adds[fid]["dlg:%s" % res]: self.adds[fid]["dlg:%s" % res].append(who)
        self.ref = Ref(d)

    # --- свойства черты
    def text(self, fid, col):
        return self.strs.get((self.name[fid], col), (None, ""))[1]

    def label(self, fid):
        ru = self.text(fid, "NAMEREF") if fid in self.name else ""
        return "%d %s%s" % (fid, self.name.get(fid, "?"), " «%s»" % ru if ru else "")

    def funcs(self, fid):
        """(функция «черта действует», функция «взять ранг») из B3FEATEX (0..74) или B3FEATS (75+); '' - не задана."""
        r = (self.ex if fid <= LAST_ENGINE else self.b3).get(fid, {})
        return tuple("" if r.get(k) in (None, "*", "") else r[k] for k in ("PREREQUISITE_FUNCTION", "INCREMENTABLE_FUNCTION"))

    def max_ranks(self, fid):
        """(максимум рангов или None, откуда) - как IEex_GetFeatMaxPips."""
        v = (self.ex if fid <= LAST_ENGINE else self.b3).get(fid, {}).get("MAX", "")
        if v.isdigit(): return int(v), "B3FEATEX" if fid <= LAST_ENGINE else "B3FEATS"
        if fid > LAST_ENGINE: return None, "нет записи B3FEATS"
        if not self.lua_ok: return None, "нужен atlas_lua: rebuild_all.py --only lua"
        return self.featmax.get(fid, 1), "IEex_Core_State.lua" if fid in self.featmax else "по умолчанию"

    def granted(self, fid):
        """[(вид, колонка, ранг)] из FEATS.2DA: вид - class / kit / race."""
        out = []
        for cn, v in self.rows[fid].items():
            if cn in ("ID", "NAMEREF", "DESCREF") or not str(v).isdigit() or int(v) == 0: continue
            out.append(("class" if cn in CLASSES else "kit" if cn.startswith("C_") else "race", cn, int(v)))
        return out

    def rank_offset(self, fid):
        """Байт ранга в файле CRE V2.2 или None (ранг не хранится: только бит)."""
        if fid >= 112: return 0x308 + fid - 112
        if fid > LAST_ENGINE: return 0x1F3 + fid - 75
        if fid in B.FEAT_COUNT_BYTE: return B.FEAT_COUNT_BYTE[fid]
        off = self.ex.get(fid, {}).get("FEAT_COUNT_OFFSET", "")
        return int(off) - 0x59C if off.isdigit() and int(off) > 0 else None

    def needed_by(self, fid):
        """{черта: [почему]} - черты, в требованиях которых есть fid."""
        out = collections.defaultdict(list)
        for g, kinds in self.eng.items():
            if str(fid) in kinds.get("rel", []) and g in self.rows and not any(self.funcs(g)): out[g].append("движок")
        for f, ln, func, how in self.reads.get(fid, []):
            for g in self.req_funcs.get(func, ()):
                if g != fid and "Lua %s" % func not in out[g]: out[g].append("Lua %s" % func)
        return out

    def budget(self, level=30):
        """Очки черт за level уровней одного класса: {класс: всего}."""
        base = sum(self.featlvl.get(l, 0) for l in range(1, level + 1))
        return {c: base + sum(int(self.featclas.get(l, {}).get(col, 0) or 0) for l in range(1, level + 1)) for c, col in FEATCLAS.items()}

    def budget_text(self, level=30):
        if not self.featlvl: return "таблиц FEATLVL/FEATCLAS нет в atlas_2da"
        by = collections.defaultdict(list)
        for c, n in self.budget(level).items(): by[n].append(CLASS_RU[c])
        groups = sorted(by.items())
        parts = ["%s %d" % (", ".join(v), n) for n, v in sorted(groups, reverse=True) if v != groups[0][1]]
        parts.append("остальные %d" % groups[0][0] if len(groups) > 1 else "любой класс %d" % groups[0][0])
        return "всего за %d уровней одного класса: %s (%s)" % (level, "; ".join(parts), self.race_bonus())

    def race_bonus(self):
        """Черты сверх уровней по расе при создании: движок даёт +1 человеку и крепкому халфлингу, таблица IEex задаёт итог по расам."""
        table = {int(k, 16): int(v) for k, v in re.findall(r"\[0x([0-9A-Fa-f]+)\]\s*=\s*(\d+)", (self.weidu or {}).get("EX_EXTRA_FEAT_RACES", ""))}
        if not table: return "+1 человеку и крепкому халфлингу по коду движка; настройки IEex не прочитаны"
        for r in (0x10000, 0x50001): table.setdefault(r, 1)
        by = collections.defaultdict(list)
        for r, n in sorted(table.items()):
            if n: by[n].append(RACE_TO.get(r, "расе 0x%X" % r))
        text = "; ".join("+%d %s" % (n, ", ".join(v)) for n, v in sorted(by.items())) or "никому"
        return "при создании по расе ещё %s - настройка IEex ex_extra_feat_races" % text

    def budget_levels(self):
        lv = [str(l) for l in sorted(self.featlvl) if self.featlvl[l] and l <= 30]
        return "по уровню героя - на %s (FEATLVL), бонусные по классу - FEATCLAS" % (", ".join(lv[:4]) + (", …" if len(lv) > 4 else ""))

    # --- существа
    def bearers(self, fid):
        rows = self.cre_feat.get(fid, [])
        ranks = collections.Counter(n for c, n in rows)
        foes, others, forms = [], [], []
        for c, n in rows:
            ea, hp = self.cre.get(c, (0, 0))
            form_only = c in self.forms and not (self.placed.get(c) or self.rest.get(c) or self.spawned.get(c) or self.summon.get(c))
            (forms if form_only else foes if ea > 200 and hp < 900 else others).append((c, n))
        return rows, ranks, foes, others, forms

    def name_of(self, c):
        return "%s «%s»" % (c, self.names[c]) if self.names.get(c) else c

    def sources(self, c):
        """Откуда берётся существо: расстановка, отдых, скрипты, призыв, превращение, упоминание в Lua."""
        out = []
        places = self.placed.get(c, {})
        if places: out.append(", ".join("%s ×%d" % (a, k) for a, k in sorted(places.items())[:4]) + (" …" if len(places) > 4 else ""))
        if self.rest.get(c): out.append("отдых в %s" % short(sorted(self.rest[c]), 3))
        if self.spawned.get(c): out.append("создают %s" % short(sorted(self.spawned[c]), 2))
        if self.summon.get(c): out.append("вызывает эффект: %s" % short(sorted(self.summon[c]), 2))
        if self.forms.get(c): out.append("форма превращения: %s" % short(sorted(self.forms[c]), 2))
        if not out and c in self.lua_words: out.append("имя встречается в Lua")
        return "; ".join(out) or "ссылок не найдено (ARE, отдых, скрипты, спеллы, предметы, Lua)"

    def who(self, c, n):
        return "%s, ранг %d - %s" % (self.name_of(c), n, self.sources(c))


def listing(b, ids):
    print("номер имя                              название                      макс сами получают                          существ")
    for fid in ids:
        m = b.max_ranks(fid)[0]
        g = b.granted(fid)
        auto = short([cn for _, cn, _ in g], 3) if g else "-"
        print("%5d %-32s %-29s %4s %-38s %s" % (fid, b.name[fid], b.text(fid, "NAMEREF")[:29], m if m else "?", auto,
                                                len(b.cre_feat.get(fid, [])) if b.cre_ok else "?"))


def requirements(b, fid):
    print("\n-- Требования --")
    pre, inc = b.funcs(fid)
    eng = b.eng.get(fid, {}).get("need", [])
    mx = b.max_ranks(fid)[0]
    if not (pre or inc):
        if fid > LAST_ENGINE:
            print("  нет: функции в B3FEATS не заданы [F]")
        else:
            for t in eng or ["не разобраны"]: print("  движок: %s [F код]" % t)
            if eng and eng[0] != "нет": print("  Движок проверяет это и при использовании черты (HasFeat): без требований она не действует [F код].")
        return
    src = "B3FEATEX" if fid <= LAST_ENGINE else "B3FEATS"
    print("  Функции Lua из override, имена - в %s [F]:" % src)
    print("    черта действует, пока выполняется %s" % (pre or "(функция не задана: всегда)"))
    both = " и %s" % pre if pre and pre != inc and mx and mx > 1 else ""
    print("    следующий ранг можно взять, если выполняется %s%s" % (inc or "(функция не задана)", both))
    shown = []
    for fn in dict.fromkeys(x for x in (inc, pre) if x):
        if fn == "Feats_True": print("  Feats_True: без требований [F]"); continue
        if fn not in b.src:
            print("  %s: текст не найден в atlas_lua%s" % (fn, "" if b.lua_ok else " (rebuild_all.py --only lua)")); continue
        f, ln, body = b.src[fn]
        lines = [l for l in body.split("\n") if l.strip()]
        print("  %s (%s:%d):" % (fn, f, ln))
        for l in lines[:30]: print("    " + l.replace("\t", "  "))
        if len(lines) > 30: print("    … ещё %d строк" % (len(lines) - 30))
        shown.append(body)
    legend = [t for rx, t in LEGEND if any(re.search(rx, s) for s in shown)]
    if legend: print("  Обозначения: " + "; ".join(legend) + ".")


def show_settings(b, lines):
    print("  настройки IEex вашей игры: значения из IEex_WEIDU.lua, что они меняют - по коду Lua [F]:")
    if b.weidu is None:
        print("    не записаны в atlas_lua: rebuild_all.py … --only lua")
    for t in lines:
        name, _, desc = t.partition(" ")
        value = "?" if b.weidu is None else b.weidu.get(name, "не задана")
        print("    - %s = %s: %s" % (name, value, desc))


def spin_names(b, text):
    return re.sub(r"SPIN\d+", lambda m: "%s «%s»" % (m.group(0), b.spl_names[m.group(0)]) if b.spl_names.get(m.group(0)) else m.group(0), text)


def effects(b, fid):
    print("\n-- Что делает --")
    e = b.eng.get(fid, {})
    found = False
    if e.get("eff") or e.get("take") or e.get("dead"):
        found = True
        if e.get("eff"):
            print("  движок (iwd2r b3c27f3c2, T3, в игре не проверено):")
            for t in e["eff"]: print("    - " + t)
        if e.get("take"):
            print("  в момент взятия (создание героя, повышение уровня, AddFeat; у CRE из файла - не происходит):")
            for t in e["take"]: print("    - " + spin_names(b, t))
        for t in e.get("dead", []): print("  не работает: " + t)
    if e.get("set"):
        found = True
        show_settings(b, e["set"])
    lua = collections.OrderedDict()
    for f, ln, func, how in b.reads.get(fid, []):
        if not func.startswith(("Feats_", "Prereq_")): lua.setdefault((f, func), {}).setdefault(how, []).append(ln)
    if lua:
        found = True
        print("  Lua (override), чтения вне функций требований [F]:")
        for (f, func), hows in list(lua.items())[:25]:
            print("    %s %s: %s" % (f, func or "(вне функций)", "; ".join("%s - стр. %s" % ({"has": "наличие", "rank": "ранг", "ref": "по имени"}[h], short([str(x) for x in l], 6))
                                                                           for h, l in hows.items())))
        if len(lua) > 25: print("    … ещё %d функций" % (len(lua) - 25))
    if b.fe.get(fid):
        found = True
        print("  спеллы, накладываемые при взятии ранга игроком [F]:")
        nums = []
        for rank, (res, effs) in sorted(b.fe[fid].items()):
            nums += [op for op, p1, p2, r in effs]
            print("    %s: %s" % (res, "; ".join("%d%s p1=%d p2=%d%s" % (op, b.ref.tag(op), p1, p2, " " + r if r else "") for op, p1, p2, r in effs) or "без эффектов"))
    if not found:
        print("  ни в списке движка, ни в Lua чтений не найдено%s [I; не окончательно: Lua может брать номер из переменной]"
              % ("" if b.lua_ok else " (нет разбора Lua: rebuild_all.py --only lua)"))


def impact(b, fid):
    print("\n-- Кого затронет изменение --")
    g = b.granted(fid)
    if g:
        print("  Получают сами (FEATS.2DA, значение = ранг) [F]:")
        for kind, title in (("class", "классы (при создании героя и на каждом уровне этого класса)"), ("kit", "домены жреца (на первом уровне жреца)"),
                            ("race", "расы (только при создании)")):
            rows = [(cn, v) for k, cn, v in g if k == kind]
            if rows: print("    %s: %s" % (title, ", ".join("%s%s %d" % (cn, " (%s)" % CLASS_RU[cn] if cn in CLASS_RU else "", v) for cn, v in rows)))
    else:
        print("  Сама никому не выдаётся (нули в FEATS.2DA) [F].")
    print("  %s берут за очки черт; %s [F таблицы, код GetExtraFeats, настройки IEex]." % ("Остальные герои" if g else "Герои", b.budget_text()))
    need = b.needed_by(fid)
    if need:
        print("  Другие черты, где она в требованиях (иногда только для следующих рангов или как один из вариантов - см. их карточки):")
        for gid, why in sorted(need.items()): print("    %s (%s)" % (b.label(gid), ", ".join(why)))
    else:
        print("  В требованиях других черт не найдена.")
    if b.adds.get(fid):
        print("  Выдают скриптами AddFeat [F]: %s" % "; ".join("%s (%s)" % (s, short(sorted(set(w)), 6)) for s, w in sorted(b.adds[fid].items())))
    if b.memod.get(fid):
        print("  Выдают эффектом MEMODFEA [F]: %s" % "; ".join("%s %s «%s» p1=%d" % x for x in sorted(b.memod[fid])))
    if not b.cre_ok:
        print("  Существа: нет таблицы cre_feat (rebuild_all.py --only cre)."); return
    rows, ranks, foes, others, forms = b.bearers(fid)
    if not rows:
        print("  Существа: ни у одного CRE нет бита этой черты [F]."); return
    copies = lambda c: sum(b.placed.get(c, {}).values())
    print("  Существа с битом черты: %d CRE (ранг %s) [F]." % (len(rows), ", ".join("%d: %d" % (k, v) for k, v in sorted(ranks.items()))))
    count = lambda test: sum(1 for c, n in foes if test(c))
    print("    враги (EA>200, HP<900): %d CRE; в ARE расставлено копий %d; CRE: отдых %d, создают скрипты %d, призыв %d, только имя в Lua %d, ссылок не найдено %d" %
          (len(foes), sum(copies(c) for c, n in foes), count(b.rest.get), count(b.spawned.get), count(b.summon.get),
           count(lambda c: b.sources(c).startswith("имя встречается")), count(lambda c: b.sources(c).startswith("ссылок не найдено"))))
    for c, n in sorted(foes, key=lambda x: (-copies(x[0]), b.sources(x[0]).startswith("ссылок"), x[0]))[:12]: print("      " + b.who(c, n))
    if len(foes) > 12: print("      … ещё %d (полный список: ctx.py sql \"select resref, count from cre_feat where feat=%d\")" % (len(foes) - 12, fid))
    if others:
        hp = lambda c: b.cre.get(c, (0, 0))[1]
        strong = [c for c, n in sorted(others, key=lambda x: (hp(x[0]) >= 900, -hp(x[0]), x[0]))]
        print("    не враги по файлу CRE (EA <= 200 или служебные): %d; среди них бывают противники, которых скрипт делает враждебными [I]" % len(others))
        print("      самые живучие: %s" % short(["%s HP %d" % (b.name_of(c), hp(c)) for c in strong], 6))
    if forms:
        ieex = sum(1 for c, n in forms if c in b.ieex_forms)
        print("    формы превращения (Дикий облик и т.п.), в игре не стоят: %d CRE, например %s" % (len(forms), short([b.name_of(c) for c, n in forms], 4)))
        if ieex: print("      превращение IEex (MEPOLYMO, %d из них) черты формы игроку не копирует [F код; в игре не проверено]" % ieex)
        if len(forms) > ieex: print("      превращение эффектом 135 (%d): передаёт ли оно черты - не проверено [?]" % (len(forms) - ieex))
    if 0 in ranks: print("    у %d CRE бит стоит при ранге 0: чтения ранга видят 0 [F код] - действует ли черта у них, проверять по разделу «Что делает»." % ranks[0])


def changes(b, fid):
    print("\n-- Где менять (мод WeiDU) --")
    sr = lambda col: b.rows[fid].get(col, "?")
    off = b.rank_offset(fid)
    tbl = "B3FEATEX (движковые черты; функция EXTEND_FEAT_IWD2)" if fid <= LAST_ENGINE else "B3FEATS (черты IWD2EE)"
    print("  название и описание: строки TLK %s / %s (колонки NAMEREF/DESCREF в FEATS.2DA)" % (sr("NAMEREF"), sr("DESCREF")))
    print("  требования: функции Lua и колонки PREREQUISITE_FUNCTION / INCREMENTABLE_FUNCTION в %s" % tbl)
    print("  максимум рангов: колонка MAX там же; кому выдаётся сама: колонки классов, доменов и рас в FEATS.2DA")
    print("  эффект: код движка меняется только хуками IEex; Lua-эффекты - в override (файлы выше, если есть); спеллы FE_%d_<ранг>.SPL" % fid)
    if b.eng.get(fid, {}).get("set"):
        print("  настройки IEex: значения в override\\IEex_WEIDU.lua; компоненты меняют их через REPLACE_TEXTUALLY (пример - class_revisions.tpa)")
    print("  существам: бит %d в слове 0x%X CRE%s; при загрузке из файла бонусы взятия (спасброски, сопротивления, умения, FE_-спеллы) сами не появляются"
          % (fid % 32, 0x1C0 + 4 * (fid // 32), ", ранг - байт 0x%X" % off if off is not None else " (рангового байта нет)"))
    if fid >= 112:
        print("  внимание: ADD_CRE_EXTENDED_FEAT и MEMODFEA пишут ранг этой черты не в этот байт (см. ctx.py feat new) [F код репозитория IWD2EE]")


def card(b, fid):
    mx, src = b.max_ranks(fid)
    print("== Черта %s ==" % b.label(fid))
    print("%s, максимум рангов: %s (%s)." % ("Черта движка (FEATS.2DA)" if fid <= LAST_ENGINE else "Черта IWD2EE (FEATS.2DA, B3FEATS)", mx if mx else "?", src))
    desc = b.text(fid, "DESCREF")
    if desc: print("Описание из игры (TLK %s):\n%s" % (b.rows[fid].get("DESCREF"), wrap(desc)))
    elif not b.strs: print("Названия и описания: пересоберите atlas_2da (rebuild_all.py --only 2da).")
    requirements(b, fid)
    effects(b, fid)
    impact(b, fid)
    changes(b, fid)
    modal = any(t.startswith("режим") for t in b.eng.get(fid, {}).get("eff", []))
    print("\nНе учтено: %sописание из TLK может расходиться с кодом - сверяйте с разделом «Что делает»."
          % ("включают ли скрипты ИИ этот режим у существ [?]; " if modal else ""))


def new_feat(b):
    nxt = max(b.rows) + 1
    print("== Новая черта: что добавить и на что повлияет ==")
    print("Следующий номер: %d. Номера в B3FEATS.2DA должны идти подряд, иначе IEex пишет CRITICAL ERROR [F код]." % nxt)
    print("""
-- Что добавить (пункты 1-4 делает функция ADD_FEAT_IWD2 из iwd2ee/components/iwd2ee_functions.tpa) [F] --
  1. B3FEATS.2DA: имя, номер, MAX, PREREQUISITE_FUNCTION («черта действует»), INCREMENTABLE_FUNCTION («можно взять ранг»).
  2. FEATS.2DA: строка с NAMEREF, DESCREF и колонками классов, доменов, рас (ранг, выдаваемый сам; 0 - только за очки).
  3. IEex_WEIDU.lua: ex_feat_name_id["ИМЯ"] = номер.
  4. FE_<номер>_<ранг>.SPL (по желанию, до 5): накладывается, когда игрок берёт ранг.
  5. Функции требований и сам эффект: Lua в override или опкоды в FE_-спелле.

-- Существам и скриптам --""")
    print("  Внимание [F код репозитория IWD2EE; в игре не проверено]: ADD_CRE_EXTENDED_FEAT пишет ранг в байт 0x1A8+номер, а эффект MEMODFEA -")
    print("  в 0x744+номер (CGameSprite). Это верно только для номеров 75..111. Для новой черты (номер %d) это байт навыка; правильное место" % nxt)
    print("  ранга - 0x%X в CRE (0x308+номер-112). Бит черты ставится верно." % (0x308 + nxt - 112))
    print("  Эффекты взятия (FE_-спеллы, спасброски, умения) у существа из файла сами не появляются: вписать в CRE.")
    print("\n-- На что повлияет --")
    print("  Игроки: черта появится в списке при создании и повышении уровня, если выполнены требования [I, как у черт 75..113].")
    print("  Конкуренция за очки черт (%s): %s." % (b.budget_levels(), b.budget_text()))
    print("  Классы и расы с ненулевой колонкой получают сами: класс - при создании и на каждом уровне, домен - на первом уровне жреца, раса - при создании.")
    print("  Существа и их ИИ: черту не получают и не выбирают; появится только там, где впишете.")
    print("  Диалоги и скрипты: триггера «есть черта» в TRIGGER.IDS нет, есть только действие AddFeat [F]; реакция сюжета на черту - только обходным путём.")
    print("  Похожие существующие черты: ctx.py feat <часть названия> - сравните требования и силу эффекта.")


def show(d, key=""):
    b = Feats(d)
    key = (key or "").strip()
    if not key:
        print("== Черты (FEATS.2DA): %d ==\n0..%d - движок, %d..%d - IWD2EE. «Сами получают» - ненулевые колонки классов, доменов и рас; «существ» - CRE с битом черты."
              % (len(b.rows), LAST_ENGINE, LAST_ENGINE + 1, max(b.rows)))
        listing(b, sorted(b.rows))
        print("\nКарточка: ctx.py feat POWER_ATTACK (или номер, или часть названия). Новая черта: ctx.py feat new.")
        return
    if key.lower() == "new": new_feat(b); return
    if key.isdigit():
        if int(key) not in b.rows: sys.exit("СТОП: черты %s нет (0..%d)" % (key, max(b.rows)))
        card(b, int(key)); return
    if key.upper() in b.by_name: card(b, b.by_name[key.upper()]); return
    k = norm(key)
    hits = [f for f in sorted(b.rows) if k in norm(b.name[f]) or k in norm(b.text(f, "NAMEREF"))]
    exact = [f for f in hits if norm(b.text(f, "NAMEREF")) == k]
    if len(exact) == 1 or len(hits) == 1: card(b, (exact or hits)[0]); return
    if not hits: sys.exit("СТОП: черта «%s» не найдена; ctx.py feat - весь список" % key)
    print("== Черты, подходящие под «%s»: %d ==" % (key, len(hits)))
    listing(b, hits)
