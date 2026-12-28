#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""us_edges.py - единая таблица связей из готовых баз Atlas -> atlas_edges.db. Игру не читает и не меняет.

  py repo\\scripts\\us_edges.py --dir C:\\Games\\IWD2_Atlas_Tools [--out atlas_edges.db]

edge(src, role, dst, location, evidence, rule): src/dst -- читаемые ID вида 'cre:60GUARDI', 'var:GLOBAL:NAME';
evidence: parsed (поле ресурса) | engine (правило движка, не записано в файле).
source(name, status, rows): что было прочитано при сборке; status = ok | missing. Отсутствующий источник не выглядит как «связей нет»."""
import argparse, os, sqlite3, sys, time
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
SCHEMA = "1"


def up(v): return str(v or "").strip().upper()
def real(v): return up(v) not in ("", "NONE")


def build(d, out):
    tmp = out + ".new"
    if os.path.exists(tmp): os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.executescript("""create table edge(src text, role text, dst text, location text, evidence text, rule text);
create table source(name text primary key, status text, rows int);
create table meta(k text primary key, v text);""")
    cons = {}

    def rows(base, table, sql, label=None):
        """Строки источника; нет базы или таблицы -> source.status='missing' (не пустой результат)."""
        label = label or "%s.%s" % (base, table)
        f = os.path.join(d, base + ".db")
        if base not in cons:
            cons[base] = sqlite3.connect("file:%s?mode=ro" % f.replace("\\", "/"), uri=True) if os.path.isfile(f) else None
        c = cons[base]
        if c is None or not c.execute("select 1 from sqlite_master where name=?", (table,)).fetchone():
            db.execute("insert or replace into source values(?,?,?)", (label, "missing", 0)); return []
        r = c.execute(sql).fetchall()  # ошибка SQL не подавляется: сборка останавливается
        db.execute("insert or replace into source values(?,?,?)", (label, "ok", len(r))); return r

    E = []
    def add(src, role, dst, loc="", rule="", ev="parsed"): E.append((src, role, dst, loc, ev, rule))

    items = {up(r[0]) for r in rows("atlas_ext", "itm", "select resref from itm")}
    items |= {up(r[0]) for r in rows("atlas_bif", "bif_res", "select resref from bif_res where ext='ITM'")}
    spells = {up(r[0]) for r in rows("atlas_spl", "spl", "select resref from spl")}

    # RT-таблицы: ключ -> что может выпасть
    rt = rows("atlas_2da", "da_cell", "select res, row_label, col_idx, val from da_cell where res in ('RT_NORM','RT_FURY','RNDTRES')", "atlas_2da.rt")
    keys = {up(r[1]) for r in rt}
    def thing(x):
        x = up(x)
        return ("rt:" if x in keys else "itm:") + x  # строка RT важнее одноимённого ITM: движок ищет ключ в таблице (iwd2r sub_5463E0) [F код T3]
    for res, key, col, val in rt:
        if real(val) and up(val) != "NO_DROP": add("rt:" + up(key), "yields", thing(val), "%s col %s" % (up(res), col), up(res))

    for cre, slot, item in rows("atlas_cre", "cre_item", "select resref, slot, item from cre_item"):
        if real(item): add("cre:" + up(cre), "has_item", thing(item), "slot %s" % slot, "cre_item")
    for cre, kind, spl in rows("atlas_cre", "cre_spell", "select resref, kind, spell from cre_spell"):
        if real(spl): add("cre:" + up(cre), "knows", "spl:" + up(spl), str(kind), "cre_spell")
    for cre, slot, s in rows("atlas_cre", "cre_script", "select resref, slot, script from cre_script"):
        if real(s): add("cre:" + up(cre), "runs", "script:" + up(s), str(slot), "cre_script")
    for cre, dlg in rows("atlas_cre", "cre", "select resref, dialog from cre"):
        if real(dlg): add("cre:" + up(cre), "talks", "dlg:" + up(dlg), "", "cre.dialog")
    for cre, *names in rows("atlas_cre", "cre_var", "select resref, death1, death2, death3, f_dead, f_kill from cre_var"):
        for slot, n in zip(("death1", "death2", "death3", "f_dead", "f_kill"), names):
            if real(n): add("cre:" + up(cre), "death_var", "var:GLOBAL:" + up(n), slot, "cre_var", "engine")

    scripts = {up(r[0]) for r in rows("atlas_bcs", "bcs_script", "select res from bcs_script")}
    for area, s in rows("atlas_are", "are_file", "select res, script from are_file"):
        if real(s): add("are:" + up(area), "runs", "script:" + up(s), "area", "are_file.script")
        elif up(area) in scripts:   # пустое поле: движок берёт BCS с именем области (iwd2r CGameArea::Unmarshal, GemRB ForceAreaScript)
            add("are:" + up(area), "runs", "script:" + up(area), "area", "area name", "engine")

    for area, name, cre, dlg in rows("atlas_are", "are_actor", "select area, name, cre, dialog from are_actor"):
        if real(cre): add("are:" + up(area), "places", "cre:" + up(cre), name, "are_actor")
        if real(dlg): add("are:" + up(area), "talks", "dlg:" + up(dlg), name, "are_actor.dialog")
    for area, name, cre, src, slot, s in rows("atlas_are", "are_script", "select area, name, cre, src, slot, script from are_script"):
        if not real(s): continue
        add("are:" + up(area), "runs", "script:" + up(s), "%s %s %s" % (src, name, slot), "are_script")
        if src in ("actor", "embedded") and real(cre): add("cre:" + up(cre), "runs", "script:" + up(s), "%s %s %s" % (area, name, slot), "are_script")
    for area, cre in rows("atlas_are", "are_rest_cre", "select area, cre from are_rest_cre"):
        if real(cre): add("are:" + up(area), "rest_spawns", "cre:" + up(cre), "", "are_rest_cre")
    for area, ci, item in rows("atlas_are", "are_item", "select area, cont_idx, item from are_item"):
        if real(item): add("are:" + up(area), "contains", thing(item), "container %s" % ci, "are_item")
    for area, kind, name, key in rows("atlas_are", "are_container", "select area, 'container', name, key_item from are_container"):
        if real(key): add("are:" + up(area), "needs_key", thing(key), "%s %s" % (kind, name), "are_container.key_item")

    for store, item in rows("atlas_ext", "sto_sale", "select store, item from sto_sale"):
        if real(item): add("sto:" + up(store), "sells", thing(item), "", "sto_sale")
    for base, table, pre in (("atlas_ext", "itm_effect", "itm"), ("atlas_spl", "spl_effect", "spl")):
        for res, op, p1, x in rows(base, table, "select resref, opcode, p1, resource from %s where trim(coalesce(resource,''))<>''" % table):
            if not real(x): continue
            if op == 500: add("%s:%s" % (pre, up(res)), "calls", "lua:" + up(x), "op 500", table)
            else:
                dst = ("spl:" if up(x) in spells else "itm:" if up(x) in items else "res:") + up(x)
                add("%s:%s" % (pre, up(res)), "effect_ref", dst, "op %s p1=%s" % (op, p1), table)

    # Скрипты и диалоги
    def ref_edge(src, side, fn, kind, val, extra, loc, table):
        if not real(val): return
        v = up(val); cond = side == "C"
        if kind in ("var_read", "var_write", "timer"):
            role = "reads" if kind == "var_read" or (kind == "timer" and cond) else "writes"
            add(src, role, "var:%s:%s" % (up(extra), v), loc, fn)
        elif kind == "item":
            role = ("checks_item" if cond else "uses_item" if fn.startswith("UseItem") else "gives" if fn in ("CreateItem", "GiveItemCreate")
                    else "takes" if fn.startswith(("TakeParty", "Destroy")) else "handles_item")
            add(src, role, thing(v), loc, fn)
        elif kind == "cre": add(src, "spawns", "cre:" + v, loc, fn)
        elif kind == "store": add(src, "opens_store", "sto:" + v, loc, fn)
        elif kind == "area": add(src, "moves_to", "are:" + v, loc, fn)
        elif kind == "script": add(src, "runs", "script:" + v, loc, fn)
        elif kind == "dialog": add(src, "sets_dialog", "dlg:" + v, loc, fn)
        elif kind == "dialog_next":
            if "dlg:" + v != src: add(src, "goes_to", "dlg:" + v, loc, fn)
        elif kind == "spl": add(src, "casts", "spl:" + v, loc, fn)
        elif kind == "spell_id": add(src, "checks_spell" if cond else "casts", "spellid:" + v, loc, fn)
        elif kind == "lua": add(src, "calls", "lua:" + v, loc, fn)
        elif fn == "AddXPVar" and kind == "str:VarTableEntry": add(src, "rewards_xp", "xpvar:" + v, loc, fn)
        # objname, strref и прочие строковые аргументы намеренно не переводятся в рёбра (см. source 'skipped_kinds')

    for res, blk, side, fn, kind, val, extra in rows("atlas_bcs", "bcs_ref", "select res, blk, side, fn, kind, val, extra from bcs_ref"):
        ref_edge("script:" + up(res), side, fn, kind, val, extra, "blk %s" % blk, "bcs_ref")
    for res, st, tr, side, fn, kind, val, extra in rows("atlas_dlg", "dlg_ref", "select res, st, tr, side, fn, kind, val, extra from dlg_ref"):
        ref_edge("dlg:" + up(res), side, fn, kind, val, extra, "s%s t%s" % (st, tr), "dlg_ref")
    for res, blk, p1 in rows("atlas_bcs", "bcs_act", "select res, blk, p1 from bcs_act where fn='AddJournalEntry'", "atlas_bcs.journal"):
        add("script:" + up(res), "journal", "strref:%s" % p1, "blk %s" % blk, "AddJournalEntry")
    for res, st, tr, j in rows("atlas_dlg", "dlg_trans", "select res, st, tr, journal from dlg_trans where flags & 16", "atlas_dlg.journal"):
        add("dlg:" + up(res), "journal", "strref:%s" % j, "s%s t%s" % (st, tr), "dlg_trans.journal")

    db.executemany("insert into edge values(?,?,?,?,?,?)", E)
    db.executescript("create index i_src on edge(src); create index i_dst on edge(dst); create index i_role on edge(role);")
    db.execute("insert into meta values('schema',?)", (SCHEMA,))
    db.execute("insert into meta values('built_at',?)", (time.strftime("%Y-%m-%dT%H:%M:%S"),))
    db.commit()
    miss = [r[0] for r in db.execute("select name from source where status='missing'")]
    db.close()
    for c in cons.values():
        if c: c.close()
    os.replace(tmp, out)
    print("edges: %d связей; источников отсутствует: %d %s" % (len(E), len(miss), ", ".join(miss)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--dir", required=True); ap.add_argument("--out", default="")
    a = ap.parse_args()
    build(a.dir, a.out or os.path.join(a.dir, "atlas_edges.db"))
