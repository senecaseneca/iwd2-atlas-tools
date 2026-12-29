#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Чтение atlas_ref.db: вывод `ctx.py ref` и названия/пометки опкодов, триггеров и действий для других отчётов."""
import os, re, sqlite3

OP_MARK = {"unsupported": "НЕ РАБОТАЕТ", "none": "НЕ РАБОТАЕТ (нет в движке)", "converted": "заменяется движком", "ieex": "IEex"}
FN_MARK = {"dead": "НЕ РАБОТАЕТ", "assert": "НЕ РАБОТАЕТ (ошибка движка)", "stub": "ничего не делает", "ieex": "IEex", "meta": "служебное"}
STATE = {"ok": "работает", "unsupported": "НЕ РАБОТАЕТ: движок отклоняет эффект (сообщение об ошибке, эффект не применяется)", "converted": "движок заменяет номер другим",
         "none": "НЕ РАБОТАЕТ: такого номера в фабрике эффектов нет", "ieex": "добавлен IEex", "dead": "НЕ РАБОТАЕТ: движок его не проверяет", "stub": "ветка есть, но ничего не делает", "assert": "НЕ РАБОТАЕТ: ветка начинается с проверки UTIL_ASSERT(FALSE), вызов заканчивается ошибкой движка",
         "meta": "служебное: выполняется вне общего разбора действий"}


def ro(d, name):
    p = os.path.join(d, name)
    return sqlite3.connect("file:%s?mode=ro" % p.replace("\\", "/"), uri=True) if os.path.isfile(p) else None


class Ref:
    """Названия и пометки. Без atlas_ref.db всё возвращает пустые строки, отчёты остаются прежними."""

    def __init__(self, d):
        self.db = ro(d, "atlas_ref.db")
        self.ops, self.fns = {}, {}
        if self.db:
            for n, name, st, detail in self.db.execute("select n, name, status, detail from opcode"): self.ops[n] = (name, st, detail)
            for kind, i, name, st, hidden in self.db.execute("select kind, id, name, status, hidden from func"): self.fns[(kind, i)] = (name, st, hidden)

    def op_name(self, n):
        return self.ops.get(n, ("", "", ""))[0]

    def op_mark(self, n):
        if not self.db: return ""
        name, st, detail = self.ops.get(n, ("", "none", ""))
        if st == "converted": return " [заменяется на опкод %s]" % detail
        return " [%s]" % OP_MARK[st] if st in ("unsupported", "none") else ""

    def op(self, n):
        """'HP: Regeneration' / 'State: Hold [НЕ РАБОТАЕТ]'; пусто без справочника."""
        return (self.op_name(n) + self.op_mark(n)).strip()

    def tag(self, n):
        """' (HP: Regeneration)' после номера опкода в отчётах, с пометкой; пусто без справочника."""
        if not self.db: return ""
        return (" (%s)" % self.op_name(n) if self.op_name(n) else "") + self.op_mark(n)

    def legend(self, nums):
        """Расшифровка номеров, напечатанных в отчёте компактно: ['17 - HP: ...', ...]."""
        if not self.db: return []
        return ["%d — %s%s" % (n, self.op_name(n) or "?", self.op_mark(n)) for n in sorted(set(nums))]

    def fn_note(self, kind, i):
        """'ничего не делает', 'скрытое действие' и т.п. для триггера/действия по номеру; пусто, если пометить нечего."""
        if not self.db: return ""
        _, st, hidden = self.fns.get((kind, i), ("", "dead", 0))
        out = [FN_MARK[st]] if st in ("dead", "assert", "stub") else []
        if hidden: out.append("скрытый триггер" if kind == "trigger" else "скрытое действие")
        return ", ".join(out)


def usage_effects(d):
    """{опкод: {(вид, resref): сколько строк}}"""
    out = {}
    for db, table, kind in (("atlas_spl.db", "spl_effect", "spl"), ("atlas_ext.db", "itm_effect", "itm"), ("atlas_cre.db", "cre_effect", "cre")):
        c = ro(d, db)
        if not c: continue
        for n, res, k in c.execute("select opcode, upper(resref), count(*) from %s group by 1, 2" % table): out.setdefault(n, {})[(kind, res)] = k
        c.close()
    return out


def usage_scripts(d, ref):
    """{('trigger'|'action', номер): {('bcs'|'dlg', файл): сколько раз}} по разборам BCS и DLG."""
    out = {}
    def add(kind, i, where, res, k=1):
        w = out.setdefault((kind, i), {}); w[(where, res)] = w.get((where, res), 0) + k
    c = ro(d, "atlas_bcs.db")
    if c:
        for kind, table, col in (("trigger", "bcs_cond", "tid"), ("action", "bcs_act", "aid")):
            for i, res, k in c.execute("select %s, res, count(*) from %s group by 1, 2" % (col, table)): add(kind, i, "bcs", res, k)
        c.close()
    c = ro(d, "atlas_dlg.db")
    if c and ref.db:
        ids = {}
        for kind, i, names in ref.db.execute("select kind, id, ids_names from func where ids_names<>''"):
            for n in names.split("; "): ids.setdefault((kind, n.split("(")[0].lower()), i)
        texts = [("trigger", r, t) for r, t in c.execute("select res, trig from dlg_state where trig<>''")]
        texts += [("trigger", r, t) for r, t in c.execute("select res, trig from dlg_trans where trig<>''")]
        texts += [("action", r, t) for r, t in c.execute("select res, act from dlg_trans where act<>''")]
        for kind, res, text in texts:
            for name in re.findall(r"\b([A-Za-z_]\w*)\s*\(", re.sub(r'"[^"\n]*"', '""', text)):
                i = ids.get((kind, name.lower()))
                if i is not None: add(kind, i, "dlg", res)
        c.close()
    return out


def places(u, limit=8):
    if not u: return "не найдено в разобранных данных"
    keys = sorted(u)
    s = ", ".join("%s:%s%s" % (a, b, " x%d" % u[(a, b)] if u[(a, b)] > 1 else "") for a, b in keys[:limit])
    return "%d (%s%s)" % (sum(u.values()), s, ", ещё %d файлов" % (len(keys) - limit) if len(keys) > limit else "")


def fn_label(kind, i):
    return "0x%04X" % i if kind == "trigger" else str(i)


def card_op(db, n, uses, limit):
    r = db.execute("select name, src_name, status, detail, params, descr from opcode where n=?", (n,)).fetchone()
    if not r: print("## Эффект %d\n- в движке и в IESDP такого номера нет [F код]" % n); return
    name, src, st, detail, params, descr = r
    print("## Эффект %d — %s%s" % (n, name or "?", "" if src == "iesdp" else " (имя из кода)"))
    extra = " -> опкод %s" % detail if st == "converted" else " (класс %s)" % detail if detail else ""
    print("- состояние: %s%s [F код; в игре не проверено]" % (STATE.get(st, st), extra))
    if params: print("- параметры (IESDP): %s" % params)
    if descr: print("- описание (IESDP):\n" + "\n".join("  > " + l for l in descr[:limit].split("\n")) + ("\n  > …" if len(descr) > limit else ""))
    print("- в данных игры [F]: %s" % places(uses.get(n, {})))
    print()


def card_fn(db, kind, i, uses, limit):
    r = db.execute("select name, ids_names, in_ids, status, hidden, detail, note, hint, iesdp_name, params, descr, flags from func where kind=? and id=?", (kind, i)).fetchone()
    title = "Триггер" if kind == "trigger" else "Действие"
    if not r: print("## %s %s\n- в движке и в IDS игры такого номера нет [F]" % (title, fn_label(kind, i))); return
    name, ids_names, in_ids, st, hidden, detail, note, hint, iname, params, descr, flags = r
    print("## %s %s — %s" % (title, fn_label(kind, i), name or "(без имени)"))
    ids_file = "TRIGGER.IDS" if kind == "trigger" else "ACTION.IDS"
    print("- в %s игры: %s [F]" % (ids_file, ids_names if in_ids else "нет"))
    print("- состояние: %s%s [F код: %s; в игре не проверено]" % (STATE.get(st, st), "; скрытое (в IDS игры нет)" if hidden else "", detail or "обработчика нет"))
    if hidden: print("- чтобы вызвать из своего скрипта, добавить строку в %s (WeiDU APPEND); параметры берутся по коду [I]" % ids_file)
    if note: print("- примечание [F код]: %s" % note)
    if hint and hint.lower() not in (name or "").lower(): print("- в комментарии кода: %s" % hint)
    if iname and iname.lower() != (name or "").lower(): print("- имя в IESDP: %s" % iname)
    if flags: print("- пометка IESDP: %s" % flags)
    if params: print("- параметры (IESDP): %s" % params)
    if descr: print("- описание (IESDP):\n" + "\n".join("  > " + l for l in descr[:limit].split("\n")) + ("\n  > …" if len(descr) > limit else ""))
    print("- в скриптах и диалогах игры [F]: %s" % places(uses.get((kind, i), {})))
    print()


def summary(db, d, ref):
    meta = dict(db.execute("select k, v from meta"))
    print("# Справочник движка: эффекты, триггеры, действия")
    print("- факты о движке: %s" % meta.get("facts", "?"))
    print("- названия и описания: IESDP %s" % meta.get("iesdp", "?"))
    print("- «не работает» значит: в коде движка нет обработки или он отклоняет вызов; в игре не проверено [F код]")
    ue, us = usage_effects(d), usage_scripts(d, ref)
    ops = db.execute("select n, name, status, detail from opcode order by n").fetchall()
    bad = [o for o in ops if o[2] in ("unsupported", "none")]
    used = [o for o in bad if o[0] in ue]
    print("\n## Эффекты: %d номеров, не работают %d" % (len(ops), len(bad)))
    if used:
        print("\nИз неработающих используются в данных игры [F]:\n\n| опкод | название | где |\n|---|---|---|")
        for n, name, st, detail in used: print("| %d | %s | %s |" % (n, name, places(ue[n])))
    unused = [str(o[0]) for o in bad if o[0] not in ue]
    if unused: print("\nНе используются, но брать их в мод нельзя: %s" % ", ".join(unused))
    conv = ["%d -> %s" % (o[0], o[3]) for o in ops if o[2] == "converted"]
    if conv: print("\nЗаменяются движком: %s" % ", ".join(conv))
    for kind, title in (("trigger", "Триггеры"), ("action", "Действия")):
        rows = db.execute("select id, name, status, hidden, note, hint, iesdp_name from func where kind=? order by id", (kind,)).fetchall()
        dead = [r for r in rows if r[2] in ("dead", "assert", "stub")]
        hid = [r for r in rows if r[3]]
        print("\n## %s: %d номеров, не работают или пустые %d, скрытых %d" % (title, len(rows), len(dead), len(hid)))
        if dead:
            print("\n| номер | имя | состояние | в скриптах и диалогах [F] |\n|---|---|---|---|")
            for i, name, st, *_ in dead: print("| %s | %s | %s | %s |" % (fn_label(kind, i), name or "(без имени)", FN_MARK[st], places(us.get((kind, i), {}), 4)))
        if hid:
            print("\nСкрытые (движок обрабатывает, в IDS игры нет):\n\n| номер | имя в коде или IESDP | что делает (по коду) |\n|---|---|---|")
            for i, name, st, hidden, note, hint, iname in hid:
                names = " / ".join(dict.fromkeys(x for x in (iname, hint) if x)) or "(без имени)"
                print("| %s | %s | %s |" % (fn_label(kind, i), names, note or "—"))
            if any(not r[4] for r in hid): print("\n«—»: что делает, по коду не разбиралось [?].")
    ie = db.execute("select 'опкод ' || n, name, n from opcode where status='ieex'").fetchall()
    fx = db.execute("select kind, name, id from func where status='ieex' order by kind").fetchall()
    print("\n## Добавляет IEex (без IEex этих номеров нет) [F]")
    for label, name, n in ie: print("- %s %s, использований в данных игры: %d" % (label, name, sum(ue.get(n, {}).values())))
    for kind, name, i in fx: print("- %s %s %s, использований в скриптах и диалогах: %d" % ("триггер" if kind == "trigger" else "действие", fn_label(kind, i), name, sum(us.get((kind, i), {}).values())))
    print("\nПодробнее: ctx.py ref <номер | 0x... | часть имени>, например ref op:98, ref 0x407F, ref PartyRested.")


def search(db, q):
    """Кандидаты по имени/подсказке/примечанию: [('op'|'trigger'|'action', номер, имя)]"""
    like = "%" + q.lower().replace("%", "").replace("_", r"\_") + "%"
    res = [("op", n, name) for n, name in db.execute(r"select n, name from opcode where lower(name) like ? escape '\' order by n", (like,))]
    res += [(k, i, name or iname or hint or "(без имени)") for k, i, name, iname, hint in db.execute(
        r"select kind, id, name, iesdp_name, hint from func where lower(name || ' ' || ids_names || ' ' || iesdp_name || ' ' || hint || ' ' || note) like ? escape '\' order by kind, id", (like,))]
    exact = [r for r in res if (r[2] or "").lower() == q.lower()]
    return exact or res


def show(d, keys, limit=1500):
    ref = Ref(d)
    if not ref.db: raise SystemExit("СТОП: нет %s (rebuild_all.py --only ref,manifest)" % os.path.join(d, "atlas_ref.db"))
    db = ref.db
    if not keys: summary(db, d, ref); return
    ue, us = usage_effects(d), usage_scripts(d, ref)
    for key in keys:
        k = key.strip()
        m = re.fullmatch(r"(?i)(?:op|opcode|эффект):?(\d+)", k)
        if m: card_op(db, int(m.group(1)), ue, limit); continue
        m = re.fullmatch(r"(?i)(?:act|action|действие):?(\d+)", k)
        if m: card_fn(db, "action", int(m.group(1)), us, limit); continue
        m = re.fullmatch(r"(?i)(?:tr|trigger|триггер):?(0x[0-9a-f]+|\d+)|(0x[0-9a-f]+)", k)
        if m: card_fn(db, "trigger", int(m.group(1) or m.group(2), 0), us, limit); continue
        if k.isdigit():
            card_op(db, int(k), ue, limit); card_fn(db, "action", int(k), us, limit); continue
        found = search(db, k)
        if not found: print("## %s\n- не найдено среди названий эффектов, триггеров и действий [?]\n" % k)
        elif len(found) <= 4:
            for kind, i, _ in found: card_op(db, i, ue, limit) if kind == "op" else card_fn(db, kind, i, us, limit)
        else:
            print("## %s: найдено %d\n\n| вид | номер | имя |\n|---|---|---|" % (k, len(found)))
            for kind, i, name in found[:60]: print("| %s | %s | %s |" % ({"op": "эффект", "trigger": "триггер", "action": "действие"}[kind], "op:%d" % i if kind == "op" else fn_label(kind, i) if kind == "trigger" else "act:%d" % i, name))
            if len(found) > 60: print("… уточните запрос")
            print()
