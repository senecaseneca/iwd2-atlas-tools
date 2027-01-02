#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ctx.py xp [ARxxxx] [--party N]: опыт и уровень героя по областям для отряда из N и для соло. Базы только читает.

Что считается (по коду iwd2r b3c27f3c2, уровень доверия T3):
  убийство  = MONCRATE[уровень отряда][CR-1] >> 1; на HoF к CR врага +10 (проверено в игре на трёх врагах);
  награда   = AddXPVar: значение строки EXPTABLE, уровень отряда не влияет; AddexperienceParty: число из действия;
              AddExperiencePartyCR: как убийство, но без +10;
  каждое начисление делится на живых поровну, затем штраф за мультикласс конкретного героя;
  уровень   = XPLEVEL, потолок из настроек IEex (atlas_lua.lua_setting)."""
import collections, os, re, sqlite3, sys
import atlas_build as B

AW = re.compile(r'AddXPVar\("([^"]*)",\s*(\d+)\)', re.I)
AF = re.compile(r'AddexperienceParty\((\d+)\)', re.I)
AC = re.compile(r'AddExperiencePartyCR\((\d+)\)', re.I)
SG = re.compile(r'SetGlobal\("([^"]+)",\s*"GLOBAL",\s*(-?\d+)\)', re.I)


def num(v): return "{:,}".format(int(v)).replace(",", " ")


def open_db(d, name, must=True):
    f = os.path.join(d, name + ".db")
    if not os.path.isfile(f):
        if must: sys.exit("СТОП: нет %s (rebuild_all.py)" % f)
        return None
    return sqlite3.connect("file:%s?mode=ro" % f.replace("\\", "/"), uri=True)


def has(c, table): return bool(c and c.execute("select 1 from sqlite_master where name=?", (table,)).fetchone())


def cutscene_only(bcs):
    """Имена персонажей, которых катсцена только показывает: в блоке с одним условием True() после CutSceneId персонаж сам
    открывается (HideCreature(Myself,FALSE)) и там же удаляется (DestroySelf). Такая запись ARE - не отдельный враг [I по скриптам].
    -> {имя строчными: {скрипты}}"""
    true_only = {(r, k) for r, k in bcs.execute("select res, blk from bcs_cond group by res, blk having count(*)=1 and max(fn)='True'")}
    out, cur, actor, shown = collections.defaultdict(set), None, None, False
    for res, blk, resp, fn, o0, o1, p1 in bcs.execute("select res, blk, resp, fn, o0, o1, p1 from bcs_act order by res, blk, resp, ord"):
        if (res, blk, resp) != cur: cur, actor, shown = (res, blk, resp), None, False
        if fn == "CutSceneId": actor, shown = (o1 or "").strip('"').lower(), False
        elif actor and not o0 and (res, blk) in true_only:      # o0 - чужой исполнитель (ActionOverride)
            if fn == "HideCreature" and not p1 and (o1 or "").strip('"').lower() in ("myself", actor): shown = True
            elif fn == "DestroySelf" and shown: out[actor].add(res)
    return out


class Game:
    def __init__(self, d):
        da = open_db(d, "atlas_2da"); cre = open_db(d, "atlas_cre"); are = open_db(d, "atlas_are")
        self.bcs = open_db(d, "atlas_bcs"); self.dlg = open_db(d, "atlas_dlg"); self.edges = open_db(d, "atlas_edges")
        ext = open_db(d, "atlas_ext", False); lua = open_db(d, "atlas_lua", False)
        cells = lambda r: da.execute("select row_idx, row_label, col_idx, val from da_cell where upper(res)=? order by row_idx, col_idx", (r,)).fetchall()
        self.moncrate = {(ri + 1, ci + 1): int(v) for ri, rl, ci, v in cells("MONCRATE") if str(v).lstrip("-").isdigit()}
        self.crate_rows = max(r for r, c in self.moncrate) if self.moncrate else 0
        rows = collections.defaultdict(list)
        for ri, rl, ci, v in cells("XPLEVEL"): rows[rl.upper()].append(int(v))
        if not rows or not self.moncrate: sys.exit("СТОП: в atlas_2da.db нет MONCRATE или XPLEVEL")
        self.xplevel = rows.get("FIGHTER") or next(iter(rows.values()))
        self.xplevel_same = len({tuple(v) for v in rows.values()}) == 1
        self.exptable = {rl.lower(): int(v) for ri, rl, ci, v in cells("EXPTABLE") if ci == 0}
        # настройки IEex: потолок уровня, надбавка уровня рас (ECL), штраф за мультикласс
        self.set = {}
        if has(lua, "lua_setting"):
            for f, k, v in lua.execute("select file, key, value from lua_setting where lower(file) != 'ieex_weidu.lua'"): self.set[k.upper()] = v
        self.known = bool(self.set)
        on = lambda k: self.set.get(k) == "true"
        if not self.known: self.cap, self.xpcap = len(self.xplevel), -1
        elif on("EX_XPCAP"): self.cap, self.xpcap = int(self.set.get("LEVEL_CAP", 30)), int(self.set.get("XP_CAP", -1))
        else: self.cap, self.xpcap = 30, 528000
        self.ecl = None if not self.known else not on("EX_LVADJ")
        self.penalty = None if not self.known else not on("EX_FAVCL")

        self.cre = {r[0].upper(): (r[1] or 0, r[2] or 0, r[3] or 0) for r in cre.execute("select resref, ea, cr, hp from cre")}
        self.names = {}
        if has(ext, "cre_name"): self.names = {r[0].upper(): r[1] for r in ext.execute("select resref, name from cre_name")}
        self.areas = {r[0].upper(): (r[1] or 0, r[2] or 0, (r[3] or "").upper()) for r in are.execute("select res, lvl2, lvl3, script from are_file")}
        self.actors = collections.defaultdict(list)
        self.cre_areas = collections.defaultdict(set); self.dlg_areas = collections.defaultdict(set); self.scr_areas = collections.defaultdict(set)
        cameo = cutscene_only(self.bcs)
        self.cameos = []        # не посчитанные враги: (область, CRE, имя в ARE)
        for area, c, diff, dlg, name in are.execute("select area, cre, diff, dialog, name from are_actor"):
            A, C = area.upper(), (c or "").upper()
            self.cre_areas[C].add(A)
            if (name or "").lower() not in cameo: self.actors[A].append((C, diff))
            else:
                ea, cr, hp = self.cre.get(C, (0, 0, 0))
                if ea > 200 and hp < 900: self.cameos.append((A, C, name))
            if dlg and dlg.upper() != "NONE": self.dlg_areas[dlg.upper()].add(A)
        for r, (l2, l3, s) in self.areas.items():
            self.scr_areas[r].add(r)   # скрипт области: BCS с именем области, даже если поле ARE пустое (iwd2r CGameArea::Unmarshal) [I]
            if s: self.scr_areas[s].add(r)
        for area, s in are.execute("select area, script from are_script"):
            self.scr_areas[(s or "").upper()].add(area.upper())
        self.dlg_who = {}
        for c, dlg in cre.execute("select resref, dialog from cre order by resref"):
            if dlg and dlg.upper() != "NONE":
                self.dlg_areas[dlg.upper()] |= self.cre_areas.get(c.upper(), set())
                if self.names.get(c.upper()) and self.cre_areas.get(c.upper()): self.dlg_who.setdefault(dlg.upper(), self.names[c.upper()])
        for c, s in cre.execute("select resref, script from cre_script"):
            if s: self.scr_areas[s.upper()] |= self.cre_areas.get(c.upper(), set())
        self.books = []
        if has(ext, "itm_effect"):
            names = {r[0].upper(): r[1] for r in ext.execute("select resref, name from itm")} if has(ext, "itm") else {}
            for res, p1 in ext.execute("select distinct upper(resref), p1 from itm_effect where opcode=104 and p2=0 and target=1 and p1>0 order by 1"):
                self.books.append((res, names.get(res, ""), p1))
        self._read_awards()

    # --- где находится источник награды
    def where_areas(self, kind, res):
        return (self.dlg_areas if kind == "dlg" else self.scr_areas).get(res, set())

    def prefix_area(self, res):
        m = re.match(r"(\d\d)", res)
        c = sorted(a for a in self.areas if m and a[2:4] == m.group(1))
        return c[0] if c else None

    def primary(self, where):
        """Одна область для подсчёта: среди областей источников - с тем же двузначным префиксом, что у ресурса; иначе по префиксу."""
        cand = set()
        for kind, res in where: cand |= self.where_areas(kind, res)
        if cand:
            pref = {r[:2] for k, r in where if r[:2].isdigit()}
            return (sorted(a for a in cand if a[2:4] in pref) or sorted(cand))[0]
        for kind, res in sorted(where):
            a = self.prefix_area(res)
            if a: return a
        return None

    # --- награды
    def _read_awards(self):
        raw, cr_raw, self.unknown = [], {}, collections.defaultdict(set)   # raw: (ключ, значение, (вид, ресурс), {(переменная, значение)})
        self.hof_start, self.hof_src = {}, set()   # N героев -> опыт на героя; скрипты, которые его выдают

        def quest(label, strref, src, sets):
            v = self.exptable.get(label.lower())
            if v is None: self.unknown[label].add(src[1]); return
            raw.append((("V", label.lower(), str(strref)), v, src, sets))

        flat = {}   # диалог -> [наибольшее число, переменные]: разные числа AddexperienceParty в одном диалоге - исходы одного решения
        for res, act in self.dlg.execute("select upper(res), act from dlg_trans where act<>''"):
            sets = {(m.group(1).upper(), m.group(2)) for m in SG.finditer(act)}
            for m in AW.finditer(act): quest(m.group(1), m.group(2), ("dlg", res), sets)
            for m in AF.finditer(act):
                e = flat.setdefault(res, [0, set()]); e[0] = max(e[0], int(m.group(1))); e[1] |= sets
            for m in AC.finditer(act):
                k = ("dlg", res)   # разные CR в одном диалоге - варианты одной награды, берётся больший
                cr_raw[k] = (max(int(m.group(1)), cr_raw.get(k, (0, None))[0]), ("dlg", res))
        for res, (v, sets) in flat.items(): raw.append((("F", res), v, ("dlg", res), sets))

        conds = collections.defaultdict(list)
        for res, blk, fn, neg, p1, p2, s1, obj in self.bcs.execute(
                "select upper(c.res), c.blk, c.fn, c.neg, c.p1, c.p2, c.s1, c.obj from bcs_cond c where exists (select 1 from bcs_act a where a.res=c.res and a.blk=c.blk and a.fn like 'Add%') order by c.res, c.blk, c.ord"):
            conds[(res, blk)].append((fn, neg, p1, p2, s1, obj))
        blocks = collections.defaultdict(list)
        for res, blk, resp, fn, p1, s1 in self.bcs.execute(
                "select upper(a.res), a.blk, a.resp, a.fn, a.p1, a.s1 from bcs_act a where exists (select 1 from bcs_act x where x.res=a.res and x.blk=a.blk and x.fn like 'Add%') order by a.res, a.blk, a.resp, a.ord"):
            blocks[(res, blk, resp)].append((fn, p1, s1))
        for (res, blk, resp), acts in blocks.items():
            sets = {((s1 or "")[6:].upper(), str(p1)) for fn, p1, s1 in acts if fn == "SetGlobal" and (s1 or "")[:6].upper() == "GLOBAL"}
            cl = conds.get((res, blk), [])
            party = [p1 for fn, neg, p1, p2, s1, obj in cl if fn == "NumInParty" and not neg]
            hof = any(fn == "IsHeartOfFuryModeOn" and not neg for fn, neg, p1, p2, s1, obj in cl)
            for fn, p1, s1 in acts:
                f = (fn or "").lower()
                if f == "addxpvar": quest(s1 or "", p1, ("script", res), sets)
                elif f == "addexperienceparty":
                    if hof and party:
                        self.hof_start[party[0]] = p1 // max(party[0], 1); self.hof_src.add(res)
                    else: raw.append((("F", res, p1), p1, ("script", res), sets))
                elif f == "addexperiencepartycr":
                    k = ("script", res, tuple(c for c in cl if c[0] != "CheckAreaDiffLevel"))  # ступени сложности - одна награда
                    cr_raw[k] = (max(p1, cr_raw.get(k, (0, None))[0]), ("script", res))

        keys = {}
        for k, v, src, sets in raw:
            e = keys.setdefault(k, [v, set(), set()])
            e[1].add(src); e[2] |= sets
        self.n_raw = len(keys)
        self.sum_all = sum(e[0] for e in keys.values())
        parent = {k: k for k in keys}

        def find(k):
            while parent[k] != k: parent[k] = parent[parent[k]]; k = parent[k]
            return k
        by_var = collections.defaultdict(list)
        for k, e in keys.items():
            for s in e[2]: by_var[s].append(k)
        for lst in by_var.values():   # награды, ставящие одну и ту же GLOBAL=значение, - ветки одной награды
            for k in lst[1:]: parent[find(k)] = find(lst[0])
        groups = collections.defaultdict(list)
        for k in keys: groups[find(k)].append(k)
        self.quests = []   # (значение, источники, ключи)
        for g in groups.values():
            where = set().union(*(keys[k][1] for k in g))
            self.quests.append((max(keys[k][0] for k in g), where, sorted(g, key=str)))
        self.cr_awards = [(cr, {src}) for cr, src in cr_raw.values()]
        self.quest_by_area = collections.defaultdict(list); self.cr_by_area = collections.defaultdict(list)
        for q in self.quests: self.quest_by_area[self.primary(q[1])].append(q)
        for c in self.cr_awards: self.cr_by_area[self.primary(c[1])].append(c)
        self.spawns = collections.defaultdict(list)   # область -> [(CRE, источник)]
        for src, dst in self.edges.execute("select src, dst from edge where role='spawns'"):
            kind, res = src.split(":", 1); c = dst.split(":", 1)[1]
            ea, cr, hp = self.cre.get(c, (0, 0, 0))
            if ea > 200 and hp < 900: self.spawns[self.primary({("dlg" if kind == "dlg" else "script", res)})].append((c, res))

    def source_name(self, kind, res):
        who = self.dlg_who.get(res) if kind == "dlg" else ""
        return "%s:%s%s" % (kind, res, " (%s)" % who if who else "")

    # --- числа
    def level(self, xp):
        lv = 1
        for i, need in enumerate(self.xplevel):
            if xp >= need: lv = i + 1
        return min(lv, self.cap)

    def crate(self, cr, level):
        if cr <= 0: return 0
        return self.moncrate.get((max(1, min(level, self.crate_rows)), cr), 0) >> 1

    def kill(self, c, level): return self.crate(self.cre[c][1] + B.XP_OFF, level)

    def placed(self, area, level):
        """Враги записей области, видимые отряду данного уровня (ступени ARE: lvl2/lvl3, маска diff)."""
        l2, l3, s = self.areas[area]
        bit = 4 if level >= l3 else (2 if level >= l2 else 1)
        out = []
        for c, mask in self.actors.get(area, []):
            ea, cr, hp = self.cre.get(c, (0, 0, 0))
            if ea > 200 and hp < 900 and mask & bit: out.append(c)   # HP 900+ - служебные существа
        return out

    def run(self, party, penalty=0):
        """Проход областей по номерам; уровень отряда на входе задаёт ступень врагов. -> (строки по областям, итоги на героя)."""
        hof = B.XP_OFF > 0
        start = self.hof_start.get(party, max(self.hof_start.values(), default=0)) if hof else 0
        share = lambda v: (v // party) * (100 - penalty) // 100
        total = lambda: {"start": 0, "kill": 0, "quest": 0, "cr": 0, "spawn": 0}
        t = total(); xp = 0; rows = []
        if start: t["start"] = start * (100 - penalty) // 100; xp = t["start"]
        for area in sorted(self.areas) + [None]:
            lv = self.level(xp)
            foes = self.placed(area, lv) if area else []
            k = sum(share(self.kill(c, lv)) for c in foes)
            q = sum(share(v) for v, w, g in self.quest_by_area.get(area, []))
            c = sum(share(self.crate(v, lv)) for v, w in self.cr_by_area.get(area, []))
            s = sum(share(self.kill(x, lv)) for x, r in self.spawns.get(area, []))
            xp += k + q + c
            if self.xpcap > 0: xp = min(xp, self.xpcap)
            t["kill"] += k; t["quest"] += q; t["cr"] += c; t["spawn"] += s
            rows.append({"area": area, "foes": len(foes), "in": lv, "kill": k, "quest": q, "cr": c, "spawn": s, "xp": xp, "out": self.level(xp)})
        t["xp"] = xp; t["level"] = self.level(xp)
        return rows, t


def mode_line():
    return "Heart of Fury (CR врагов +10); для обычной сложности: --normal перед командой" if B.XP_OFF else "обычная сложность (--normal); опыт за убийство на обычной сложности в игре не проверялся [I]"


def cameo_note(rows):
    return "не считаются врагами записи, которые катсцена только показывает и убирает: %s [I по скриптам]" % ", ".join(
        "%s = %s (%s)" % (n, c, a) for a, c, n in sorted(rows))


def settings_block(g):
    out = ["## Настройки установки"]
    if not g.known:
        out.append("- [?] потолок уровня, надбавка рас и штраф за мультикласс не записаны в atlas_lua.db: `rebuild_all.py --only lua,manifest`. Уровень ниже посчитан без потолка игры (до %d)" % g.cap)
    else:
        out.append("- [F] потолок уровня %d, %s (IEex_INI.lua, EX_XPCAP.lua)" % (g.cap, "предела опыта нет" if g.xpcap < 0 else "предел опыта " + num(g.xpcap)))
        out.append("- [F] надбавка уровня для аасимара, тифлинга, дроу, дуэргара, свирфнеблина: %s" % ("действует - им нужно больше опыта, чем в таблицах ниже [I]" if g.ecl else "отключена (EX_LVADJ)"))
        out.append("- [F] штраф за мультикласс: %s" % ("действует (кроме любимого класса и равных уровней)" if g.penalty else "отключён (EX_FAVCL)"))
    out.append("- [F] XPLEVEL%s: уровень 8 = %s, 20 = %s, 30 = %s опыта" % (" одинакова для всех классов" if g.xplevel_same else " (взята строка FIGHTER)", num(g.xplevel[7]), num(g.xplevel[19]), num(g.xplevel[29])))
    return "\n".join(out)


def bar(v, top, width=30):
    try: ch = "█"; ch.encode(sys.stdout.encoding or "utf-8")
    except (UnicodeError, LookupError): ch = "#"   # перенаправление в cp1251
    return ch * (0 if v <= 0 else max(1, round(v * width / top)))


def overview(g, party):
    sizes = [party] + ([1] if party != 1 else [])
    head = lambda n: "соло" if n == 1 else "отряд %d" % n
    runs = {n: g.run(n) for n in sizes}
    print("# Опыт и уровень по игре\n\nСложность: %s.\nЧисла - опыт НА ОДНОГО героя.\n" % mode_line())
    print(settings_block(g))

    print("\n## Итог за игру\n| Источник | %s | Метка |\n|---|%s---|" % (" | ".join(head(n) for n in sizes), "---|" * len(sizes)))
    for key, label, mark in (("start", "выдача на старте HoF (скрипт AR1000)", "[F]"), ("kill", "враги, записанные в областях", "[I]"),
                             ("quest", "квесты и реплики: ветки одной награды - один раз", "[I]"), ("cr", "начисления за CR из скриптов и реплик", "[I]")):
        if key == "start" and not B.XP_OFF: continue
        print("| %s | %s | %s |" % (label, " | ".join(num(runs[n][1][key]) for n in sizes), mark))
    print("| **всего** | %s | [I] |" % " | ".join("**%s**" % num(runs[n][1]["xp"]) for n in sizes))
    print("| уровень | %s | [I] |" % " | ".join("**%d**" % runs[n][1]["level"] for n in sizes))
    if g.penalty is not False:
        for p in (20, 40):
            r = {n: g.run(n, p)[1] for n in sizes}
            print("| уровень, если штраф -%d%% действовал всю игру | %s | [I] |" % (p, " | ".join("%d" % r[n]["level"] for n in sizes)))
        print("\nШтраф: -20% за каждый класс, отставший от самого высокого больше чем на уровень; любимый класс расы не считается [F код T3].")
    books = ", ".join("%s +%s" % (b[0], num(b[2])) for b in g.books)
    print("\nНе входит в «всего»:")
    print("- враги, создаваемые скриптами и репликами (CreateCreature): до +%s. Оценка верхняя: часть вызовов взаимоисключающие или повторяемые [I]" % " / +".join(num(runs[n][1]["spawn"]) for n in sizes))
    print("- ветки одной награды по отдельности: сумма всех наград %s на отряд против %s с объединением [I]" % (num(g.sum_all), num(sum(q[0] for q in g.quests))))
    print("- встречи при отдыхе и точки появления (повторяются без предела) [F]")
    if books: print("- предметы, дающие опыт читающему (opcode 104): %s [F]; где лежат: refs <RESREF>" % books)

    print("\n## По частям игры\nПорядок областей по номерам принят за порядок прохождения [I]: карта мира не разобрана.")
    print("| часть | областей | врагов (%s) | %s |" % (head(sizes[0]), " | ".join("%s: за часть | накоплено | уровень" % head(n) for n in sizes)))
    print("|---|---|---|%s" % ("---|---|---|" * len(sizes)))
    groups = sorted({r["area"][:3] for r in runs[sizes[0]][0] if r["area"]})
    for gr in groups + [None]:
        pick = {n: [r for r in runs[n][0] if (r["area"] or "")[:3] == (gr or "")] for n in sizes}
        got = {n: sum(r["kill"] + r["quest"] + r["cr"] for r in pick[n]) for n in sizes}
        if gr is None and not any(got.values()): continue
        cells = " | ".join("%s | %s | %d" % (num(got[n]), num(pick[n][-1]["xp"]), pick[n][-1]["out"]) for n in sizes)
        print("| %s | %s | %s | %s |" % (gr + "xxx" if gr else "без области", len(pick[sizes[0]]) if gr else "-", sum(r["foes"] for r in pick[sizes[0]]) if gr else "-", cells))

    print("\n## По областям\nПолоса - опыт за область на героя (%s): враги и награды." % head(sizes[0]))
    print("| область | врагов | %s | опыт за область |" % " | ".join("%s: уровень вход-выход" % head(n) for n in sizes))
    print("|---|---|%s---|" % ("---|" * len(sizes)))
    first = runs[sizes[0]][0]
    top = max(r["kill"] + r["quest"] + r["cr"] for r in first) or 1
    for i, r in enumerate(first):
        if not r["area"] or not any(runs[n][0][i][k] for n in sizes for k in ("kill", "quest", "cr")): continue
        v = r["kill"] + r["quest"] + r["cr"]
        print("| %s | %d | %s | %s %s |" % (r["area"], r["foes"], " | ".join("%d-%d" % (runs[n][0][i]["in"], runs[n][0][i]["out"]) for n in sizes), bar(v, top), num(v)))

    print("\n## Замечания")
    if g.unknown:
        print("- [I] метки AddXPVar, которых нет в EXPTABLE (по коду iwd2r такая награда опыта не даёт, в игре не проверено): " + "; ".join("`%s` в %s" % (k, ", ".join(sorted(v)[:4])) for k, v in sorted(g.unknown.items())))
    free = g.quest_by_area.get(None, [])
    if free: print("- награды без области (источник не привязан): %d на %s опыта отряда, учтены в конце" % (len(free), num(sum(q[0] for q in free))))
    print("- награда отнесена к одной области: по расстановке говорящего или скрипта, иначе по префиксу имени ресурса [I]")
    if g.cameos: print("- " + cameo_note(g.cameos))
    print("- подробности по области: xp AR5015")


def area_view(g, A, party):
    A = A.upper()
    if A not in g.areas: sys.exit("СТОП: области %s нет в atlas_are.db" % A)
    sizes = [party] + ([1] if party != 1 else [])
    head = lambda n: "соло" if n == 1 else "отряд %d" % n
    l2, l3, scr = g.areas[A]
    runs = {n: g.run(n) for n in sizes}
    row = {n: next(r for r in runs[n][0] if r["area"] == A) for n in sizes}
    print("# %s: опыт\n\nСложность: %s.\nПороги ступеней области [F %s.ARE]: lvl2=%d, lvl3=%d (средний уровень отряда).\n" % (A, mode_line(), A, l2, l3))
    # ступени, как в forest/pack
    tiers = [(lv, name) for lv, name, ok in ((max(l2 - 1, 1), "ниже %d" % l2, l2 > 1 and l3 > 1), (max(l2, 1), "%d-%d" % (max(l2, 1), l3 - 1), l3 > max(l2, 1)), (max(l3, 1), "от %d" % max(l3, 1), True)) if ok]
    count = {lv: collections.Counter(g.placed(A, lv)) for lv, name in tiers}
    foes = sorted(set().union(*count.values()) if count else set())
    print("## Расставленные враги [F записи ARE, CR из CRE]")
    if not foes: print("- нет")
    else:
        lv_one = max(l3, 1)
        print("| CRE | имя | CR | %s | опыт отряду за одного [I] |\n|---|---|---|%s---|" % (" | ".join("штук при уровне " + n for lv, n in tiers), "---|" * len(tiers)))
        for c in foes:
            cr = g.cre[c][1]
            print("| %s | %s | %d%s | %s | %s |" % (c, g.names.get(c, ""), cr, " (HoF %d)" % (cr + B.XP_OFF) if B.XP_OFF else "", " | ".join(str(count[lv][c]) for lv, n in tiers), num(g.kill(c, lv_one))))
        for lv, name in tiers:
            pool = sum(g.kill(c, lv) * k for c, k in count[lv].items())
            each = ", ".join("%s %s" % (head(n), num(sum(g.kill(c, lv) // n * k for c, k in count[lv].items()))) for n in sizes)
            print("- при уровне %s: врагов %d, опыт отряду %s; на героя %s [I]" % (name, sum(count[lv].values()), num(pool), each))
    here_cameos = [x for x in g.cameos if x[0] == A]
    if here_cameos: print("- " + cameo_note(here_cameos))

    for res in sorted(g.hof_src):
        if A in g.where_areas("script", res) and B.XP_OFF:
            print("\nНа HoF скрипт %s при входе даёт каждому герою %s опыта один раз (условие: IsHeartOfFuryModeOn) [F]" % (res, num(g.hof_start.get(party, max(g.hof_start.values())))))
    print("\n## Награды с источником в этой области")
    here = [(v, w) for v, w, keys in g.quests if any(A in g.where_areas(k, r) for k, r in w) or g.primary(w) == A]
    cr_here = [(v, w) for v, w in g.cr_awards if any(A in g.where_areas(k, r) for k, r in w) or g.primary(w) == A]
    if not here and not cr_here: print("- не найдено")
    else:
        print("| источник | опыт отряду | считается в |\n|---|---|---|")
        for v, w in sorted(here, key=lambda x: (-x[0], sorted(x[1]))):
            print("| %s | %s | %s |" % (", ".join(g.source_name(*s) for s in sorted(w)), num(v), g.primary(w) or "без области"))
        for v, w in sorted(cr_here, key=lambda x: (-x[0], sorted(x[1]))):
            print("| %s | CR %d = %s | %s |" % (", ".join(g.source_name(*s) for s in sorted(w)), v, num(g.crate(v, row[sizes[0]]["in"])), g.primary(w) or "без области"))
    sp = collections.Counter(g.spawns.get(A, []))
    print("\n## Враги, создаваемые скриптами и репликами (условно, в итог не входят)")
    if not sp: print("- не найдено")
    else:
        print("| CRE | источник | вызовов | опыт отряду за одного |\n|---|---|---|---|")
        for (c, res), k in sorted(sp.items()):
            print("| %s | %s | %d | %s |" % (c, res, k, num(g.kill(c, row[sizes[0]]["in"]))))

    print("\n## Герой в этой области (проход по номерам областей, только гарантированное) [I]")
    print("| | %s |\n|---|%s" % (" | ".join(head(n) for n in sizes), "---|" * len(sizes)))
    print("| уровень на входе | %s |" % " | ".join(str(row[n]["in"]) for n in sizes))
    for key, label in (("kill", "опыт за расставленных врагов"), ("quest", "опыт за награды, отнесённые сюда"), ("cr", "начисления за CR")):
        print("| %s | %s |" % (label, " | ".join(num(row[n][key]) for n in sizes)))
    print("| опыт всего после области | %s |" % " | ".join(num(row[n]["xp"]) for n in sizes))
    print("| уровень на выходе | %s |" % " | ".join(str(row[n]["out"]) for n in sizes))


def show(d, area="", party=6):
    g = Game(d)
    if not 1 <= party <= 6: sys.exit("СТОП: --party от 1 до 6")
    if area: area_view(g, area, party)
    else: overview(g, party)
