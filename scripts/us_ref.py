#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""us_ref.py - ТОЛЬКО ЧТЕНИЕ. Справочник движка для Атласа -> atlas_ref.db: номера эффектов (опкоды), триггеров и действий.
  состояние (работает / не работает / скрытое / IEex) - из engine_facts.tsv (код движка) и IDS установленной игры;
  названия, параметры и описания - из локальной копии IESDP (github.com/Gibberlings3/iesdp; права защищены, в репозиторий не кладём).
  py us_ref.py --dir C:\\Games\\IWD2_Atlas_Tools [--iesdp <папка>] [--ids <atlas_ids.db>] [--out <atlas_ref.db>]
Без копии IESDP справочник тоже строится: номера, состояния и имена из IDS и кода."""
import argparse, glob, html, os, re, sqlite3, subprocess, sys, textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
IESDP_HINT = "git clone --depth 1 https://github.com/Gibberlings3/iesdp"
FLAGS = (("no_result", "не даёт результата"), ("unreliable", "ненадёжно"), ("not_tested", "не проверено"), ("unknown", "неизвестно, делает ли что-то"))


def read_text(p):
    with open(p, encoding="utf-8-sig", errors="replace") as f: return f.read()


def read_facts(path):
    header, rows = [], []
    for line in read_text(path).splitlines():
        if line.startswith("#"): header.append(line[1:].strip()); continue
        if not line.strip(): continue
        kind, n, st, detail, note, hint = (line.split("\t") + [""] * 5)[:6]
        rows.append((kind, int(n, 0), st, detail, note, hint))
    return header, rows


def read_ids(db):
    """{('TRIGGER'|'ACTION', номер): [имена с параметрами]} из atlas_ids.db установленной игры."""
    if not os.path.isfile(db): sys.exit("СТОП: нет %s (сначала rebuild_all.py --only ids)" % db)
    c = sqlite3.connect("file:%s?mode=ro" % db.replace("\\", "/"), uri=True)
    out = {}
    for res, val, name in c.execute("select res, val, name from ids_sym where res in ('TRIGGER', 'ACTION') order by rowid"):
        out.setdefault((res, val), []).append(name.strip())
    c.close()
    if not out: sys.exit("СТОП: в %s нет TRIGGER/ACTION IDS" % db)
    return out


def plain(s):
    """HTML/Markdown/Liquid из IESDP -> простой текст."""
    s = re.sub(r"\{%.*?%\}|\{\{.*?\}\}", "", s, flags=re.S)
    s = re.sub(r"<li\b[^>]*>", "\n- ", s, flags=re.I)
    s = re.sub(r"<br\s*/?>|</p>|</tr>|</ul>|</ol>|</div>|</h\d>|</table>", "\n", s, flags=re.I)
    s = re.sub(r"</t[dh]>", " | ", s, flags=re.I)
    s = re.sub(r"<[^>]*>", "", s)
    s = re.sub(r"\[([^\]\n]+)\]\([^)\n]*\)", r"\1", s)
    s = html.unescape(s)
    lines = [re.sub(r"[ \t\xa0]+", " ", l).strip(" |") for l in s.split("\n")]
    return "\n".join(l for l in lines if l.strip())


def front(text):
    m = re.match(r"---[ \t]*\n(.*?)\n---[ \t]*\n?(.*)", text, re.S)
    if not m: return None, ""
    meta = {}
    for k, v in re.findall(r"^(\w+):[ \t]*(.*?)[ \t]*$", m.group(1), re.M): meta[k] = v.strip("\"'")
    return meta, m.group(2)


def iesdp_opcodes(root):
    out = {}
    for f in sorted(glob.glob(os.path.join(glob.escape(root), "_opcodes", "*.html"))):
        meta, body = front(read_text(f))
        if not meta or meta.get("iwd2") != "1" or not meta.get("n", "").isdigit(): continue
        n = int(meta["n"])
        if n in out and not f.endswith("-iwd2.html"): continue
        params = "; ".join("%s: %s" % (k, meta[k]) for k in ("param1", "param2", "param3", "param4", "param5", "special") if meta.get(k) and meta[k].lower() != "unused")
        out[n] = (meta.get("opname", ""), params, plain(body))
    return out


def iesdp_actions(root):
    out = {}
    for f in sorted(glob.glob(os.path.join(glob.escape(root), "_data", "actions", "*.yml"))):
        t = read_text(f)
        meta = dict(re.findall(r"^(\w+):[ \t]*(.*?)[ \t]*$", t, re.M))
        if meta.get("iwd2") != "1" or not meta.get("n", "").isdigit(): continue
        n = int(meta["n"])
        if n in out and re.search(r"-", os.path.basename(f)): continue  # предпочитаем <номер>.yml
        params = ", ".join("%s: %s" % p for p in re.findall(r"^[ \t]*-[ \t]*name:[ \t]*(\S+)[ \t]*\n[ \t]*type:[ \t]*(\S+)", t, re.M))
        m = re.search(r"^desc:[ \t]*\|[-+]?[ \t]*\n(.*?)(?=^\S|\Z)", t, re.M | re.S)
        desc = textwrap.dedent(m.group(1)) if m else meta.get("desc", "")
        out[n] = (meta.get("name", "").strip("\"'"), params, plain(desc), ", ".join(label for k, label in FLAGS if k in meta))
    return out


def iesdp_triggers(root):
    f = os.path.join(root, "scripting", "triggers", "iwd2triggers.htm")
    if not os.path.isfile(f): return {}
    parts = re.split(r"<strong>\s*(0x[0-9A-Fa-f]{4})\s+([^<]*?)\s*</strong>", read_text(f))
    out = {}
    for code, sig, body in zip(parts[1::3], parts[2::3], parts[3::3]):
        body = body.split("</div>")[0]
        sig = html.unescape(sig)
        out[int(code, 16)] = (sig.split("(")[0].strip(), sig, plain(body), "")
    return out


def git_rev(root):
    try: return subprocess.run(["git", "-C", root, "log", "-1", "--format=%h %cs"], capture_output=True, text=True).stdout.strip() or "?"
    except OSError: return "?"


def build(facts, ids, ops, acts, trigs):
    fop = {n: (st, d) for k, n, st, d, _, _ in facts if k == "opcode"}
    opcodes = []
    for n in sorted(set(fop) | set(ops)):
        st, detail = fop.get(n, ("none", ""))
        name, params, descr = ops.get(n, ("", "", ""))
        src = "iesdp"
        if not name or (st == "unsupported" and name.startswith("Empty") and "CGameEffect" in detail):
            src = "code"
            name = re.sub(r"^(Icewind)?CGameEffect", "", detail) if st in ("ok", "unsupported", "ieex") else ""
        opcodes.append((n, name, src, st, detail, params, descr))
    funcs = []
    for kind, ids_res, ies in (("trigger", "TRIGGER", trigs), ("action", "ACTION", acts)):
        rows = {}
        for k, n, st, d, note, hint in facts:
            if k != kind: continue
            r = rows.setdefault(n, {"st": {}, "note": "", "hint": ""})
            r["st"][st] = d; r["note"] = r["note"] or note; r["hint"] = r["hint"] or hint
        for n in sorted(set(rows) | {v for res, v in ids if res == ids_res}):
            r = rows.get(n, {"st": {}, "note": "", "hint": ""})
            st = r["st"]
            if "ieex" in st: status = "ieex"
            elif kind == "trigger":  # событие (< 0x4000) работает, только если движок его поднимает; статус - если есть проверка
                status = "ok" if ("event" in st if n < 0x4000 else ("status" in st or "compare" in st)) else "dead"
            else:
                status = next((x for x in ("meta", "stub", "assert") if x in st), "ok" if "handled" in st else "dead")
            names = ids.get((ids_res, n), [])
            iname, params, descr, flags = ies.get(n, ("", "", "", ""))
            name = names[0].split("(")[0] if names else (iname or r["hint"])
            detail = "; ".join("%s: %s" % (k, v) for k, v in sorted(st.items()))
            funcs.append((kind, n, name, "; ".join(names), int(bool(names)), status, int(not names and status not in ("dead", "assert")), detail, r["note"], r["hint"], iname, params, descr, flags))
    return opcodes, funcs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True); ap.add_argument("--iesdp", default=""); ap.add_argument("--ids", default=""); ap.add_argument("--out", default="")
    ap.add_argument("--facts", default=os.path.join(HERE, "engine_facts.tsv"))
    a = ap.parse_args()
    iesdp = a.iesdp or os.path.join(a.dir, "iesdp")
    header, facts = read_facts(a.facts)
    ids = read_ids(a.ids or os.path.join(a.dir, "atlas_ids.db"))
    have = os.path.isdir(os.path.join(iesdp, "_opcodes"))
    ops = iesdp_opcodes(iesdp) if have else {}
    acts = iesdp_actions(iesdp) if have else {}
    trigs = iesdp_triggers(iesdp) if have else {}
    if have and not (ops and acts and trigs): sys.exit("СТОП: копия IESDP в %s не разобрана (опкоды %d, действия %d, триггеры %d)" % (iesdp, len(ops), len(acts), len(trigs)))
    opcodes, funcs = build(facts, ids, ops, acts, trigs)
    out = a.out or os.path.join(a.dir, "atlas_ref.db")
    if os.path.isfile(out): os.remove(out)
    db = sqlite3.connect(out)
    db.executescript("""create table meta(k text primary key, v text);
        create table opcode(n integer primary key, name text, src_name text, status text, detail text, params text, descr text);
        create table func(kind text, id integer, name text, ids_names text, in_ids int, status text, hidden int, detail text, note text, hint text, iesdp_name text, params text, descr text, flags text, primary key(kind, id));""")
    db.executemany("insert into meta values(?,?)", [("facts", " ".join(h for h in header if not h.startswith("вид"))),
                                                    ("iesdp", git_rev(iesdp) if have else "нет (%s -> %s)" % (IESDP_HINT, iesdp))])
    db.executemany("insert into opcode values(%s)" % ",".join("?" * 7), opcodes)
    db.executemany("insert into func values(%s)" % ",".join("?" * 14), funcs)
    db.commit(); db.close()
    if not have: print("ВНИМАНИЕ: копии IESDP нет (%s): названия и описания не загружены; %s %s" % (iesdp, IESDP_HINT, iesdp))
    n = lambda k, s: sum(1 for f in funcs if f[0] == k and f[5] == s)
    print("ref: опкодов %d (не работает %d), триггеров %d (не работает %d, скрытых %d), действий %d (не работает %d, пустых %d, скрытых %d); IESDP %s -> %s"
          % (len(opcodes), sum(1 for o in opcodes if o[3] == "unsupported"),
             sum(1 for f in funcs if f[0] == "trigger"), n("trigger", "dead"), sum(1 for f in funcs if f[0] == "trigger" and f[6]),
             sum(1 for f in funcs if f[0] == "action"), n("action", "dead") + n("action", "assert"), n("action", "stub"), sum(1 for f in funcs if f[0] == "action" and f[6]),
             "есть" if have else "нет", out))


if __name__ == "__main__": main()
