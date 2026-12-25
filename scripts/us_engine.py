#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""us_engine.py - atlas_engine.db: действие/триггер/опкод -> обработчик движка (файл:строка), уровень сверки, патчи IEex.
Источники читаются на месте: клон thierbig/iwd2r (восстановленный ВАНИЛЬНЫЙ движок), клон Gibberlings3/iesdp (имена опкодов),
atlas_ids.db (имена из IDS игры), atlas_lua.db (какие патчи есть в установке). Код движка в базу не копируется.

  py repo\\scripts\\us_engine.py --dir <папка баз> --iwd2r <клон> --iesdp <клон>
"""
import argparse, csv, glob, html, os, re, sqlite3, subprocess

FUNC = re.compile(r"^(?:[\w:<>,]+[\s\*&]+)+?(\w+)::(\w+)\s*\(")
ADDR = re.compile(r"^// (0x[0-9A-Fa-f]{6,8})\b")


def read(p):
    with open(p, encoding="utf-8", errors="replace") as f: return f.read().split("\n")


def load_source(root):
    """-> (файлы {имя: строки}, функции {'Class::Name': (файл, строка, конец, адрес)}, константы {имя: число})"""
    files, funcs, consts = {}, {}, {}
    for p in sorted(glob.glob(os.path.join(root, "src", "*.h")) + glob.glob(os.path.join(root, "src", "*.cpp"))):
        name, L = os.path.basename(p), read(p)
        files[name] = L
        for i, l in enumerate(L):
            m = re.match(r"\s*#define\s+(\w+)\s+(0x[0-9A-Fa-f]+|\d+)\b", l) or re.match(r"\s*const\s+\w+\s+(\w+::\w+)\s*=\s*(0x[0-9A-Fa-f]+|\d+)\s*;", l)
            if m: consts[m[1]] = int(m[2], 0)
            if not name.endswith(".cpp"): continue
            m = FUNC.match(l)
            if not m or l.rstrip().endswith(";"): continue
            end = next((k for k in range(i + 1, len(L)) if L[k].startswith("}")), len(L) - 1)
            addr, k = None, i - 1
            while k >= 0 and L[k].startswith("//"):
                a = ADDR.match(L[k])
                if a: addr = int(a[1], 16)
                k -= 1
            funcs.setdefault("%s::%s" % (m[1], m[2]), (name, i + 1, end + 1, addr))
    return files, funcs, consts


def cases(L, start, end, consts):
    """Ветки switch внутри функции на уровне отступа первого case. -> [([(id|None, метка)], строка, тело)]"""
    indent, out, labels, body, first = None, [], [], [], 0
    for i in range(start - 1, end):
        m = re.match(r"^(\s*)(case\s+([\w:]+)\s*:|default\s*:)(.*)$", L[i])
        if m and indent is None and m[3]: indent = m[1]
        if m and m[1] == indent:
            if labels and any(x.strip() and not x.strip().startswith("//") for x in body):
                out.append((labels, first, body)); labels, body = [], []
            if not labels: first, body = i + 1, []
            lab = m[3]
            if lab:
                v = int(lab, 0) if re.match(r"(0x[0-9A-Fa-f]+|\d+)$", lab) else consts.get(lab)
                labels.append((v, lab))
            body.append(m[4])
        elif labels:
            body.append(L[i])
    if labels: out.append((labels, first, body))
    return out


def evidence(root, addr):
    if addr is None: return "нет адреса"
    p = os.path.join(root, "docs", "evidence", "%X.md" % addr)
    if not os.path.isfile(p): return "не сверено"
    for l in read(p)[:12]:
        if l.startswith("kind:"): return l.split(":", 1)[1].strip()
    return "не сверено"


def git_head(d):
    try: return subprocess.run(["git", "-C", d, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception: return "?"


def opcode_names(iesdp):
    """op098-iwd2.html важнее op098-iwd*.html и op098.html: поле iwd2: 1 в шапке."""
    best = {}
    for p in sorted(glob.glob(os.path.join(iesdp, "_opcodes", "op*.html"))):
        head = dict(re.findall(r"^(\w+):\s*(.*)$", "\n".join(read(p)[:20]), re.M))
        if head.get("iwd2") == "1" and head.get("n", "").isdigit():
            best[int(head["n"])] = html.unescape(head.get("opname", "").strip().strip('"'))
    return best


def ids_names(d, res):
    f = os.path.join(d, "atlas_ids.db")
    c = sqlite3.connect("file:%s?mode=ro" % f.replace("\\", "/"), uri=True)
    out = {}
    for val, name in c.execute("select val, name from ids_sym where res=?", (res,)): out.setdefault(val, []).append(name)
    return {k: " / ".join(v) for k, v in out.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".")
    ap.add_argument("--iwd2r", required=True)
    ap.add_argument("--iesdp", required=True)
    ap.add_argument("--out", help="куда писать (по умолчанию <dir>/atlas_engine.db)")
    a = ap.parse_args()
    for p in (os.path.join(a.iwd2r, "src", "CGameEffect.cpp"), os.path.join(a.iesdp, "_opcodes"), os.path.join(a.dir, "atlas_ids.db"), os.path.join(a.dir, "atlas_lua.db")):
        if not os.path.exists(p): raise SystemExit("СТОП: нет " + p)
    files, funcs, consts = load_source(a.iwd2r)
    names = {"action": ids_names(a.dir, "ACTION"), "trigger": ids_names(a.dir, "TRIGGER"), "opcode": opcode_names(a.iesdp)}
    src_of = {"action": "ACTION.IDS игры", "trigger": "TRIGGER.IDS игры", "opcode": "IESDP (iwd2)"}
    by_name = {}
    for k in funcs: by_name.setdefault(k.split("::")[1], []).append(k)
    DISPATCH = [("action", "CGameAIBase::ExecuteAction"), ("action", "CGameSprite::ExecuteAction"),
                ("trigger", "CGameAIBase::EvaluateStatusTrigger"), ("trigger", "CGameSprite::EvaluateStatusTrigger"),
                ("trigger", "CGameObject::EvaluateStatusTrigger"), ("opcode", "CGameEffect::DecodeEffect")]
    E, problems = [], []
    for kind, disp in DISPATCH:
        if disp not in funcs: problems.append("нет функции " + disp); continue
        dfile, dline, dend, _ = funcs[disp]
        found = cases(files[dfile], dline, dend, consts)
        if not found: problems.append("нет веток switch в " + disp)
        for labels, line, body in found:
            text = "\n".join(x.split("//")[0] for x in body)
            target, inline = None, 1
            if kind == "opcode":
                m = re.search(r"new\s+(\w+)\s*\(", text)
                if m: target = next((k for k in (m[1] + "::ApplyEffect", m[1] + "::" + m[1]) if k in funcs), None)
            else:
                m = re.search(r"(?:returnValue|bResult)\s*=\s*(?:(\w+)::)?(\w+)\s*\(", text)
                if m and not m[2].startswith(("Get", "static_cast")):
                    cand = by_name.get(m[2], [])
                    cls = m[1] or disp.split("::")[0]
                    target = "%s::%s" % (cls, m[2]) if "%s::%s" % (cls, m[2]) in cand else (cand[0] if len(cand) == 1 else None)
            if target: hfile, hline, _, addr = funcs[target]; inline = 0
            else: hfile, hline, addr = dfile, line, funcs[disp][3]
            for v, lab in labels:
                if v is None: problems.append("%s: не разрешена метка %s (строка %d)" % (disp, lab, line)); continue
                E.append((kind, v, names[kind].get(v, ""), src_of[kind], disp, dfile, line, target or disp, hfile, hline, addr, evidence(a.iwd2r, addr), inline))
    have = {(e[0], e[1]) for e in E}
    for kind, mp in names.items():
        for v, n in mp.items():
            if (kind, v) not in have: E.append((kind, v, n, src_of[kind], None, None, None, None, None, None, None, None, None))

    lua = sqlite3.connect("file:%s?mode=ro" % os.path.join(a.dir, "atlas_lua.db").replace("\\", "/"), uri=True)
    present = set()
    for (x,) in lua.execute("select distinct addr from lua_hook where addr<>''"):
        try: present.add(int(x, 16))
        except (ValueError, TypeError): pass
    H = []
    with open(os.path.join(a.iwd2r, "docs", "ieex", "site-triage.tsv"), encoding="utf-8", errors="replace", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            x = int(r["address"], 16)
            H.append((r["iwd2r_function"], x, r["kind"], r["lua_site"], r["what"], int(x in present)))

    out = a.out or os.path.join(a.dir, "atlas_engine.db")
    tmp = out + ".tmp"
    if os.path.exists(tmp): os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.executescript("""create table entry(kind text, id int, name text, name_src text, dispatcher text, disp_file text, disp_line int, handler text, file text, line int, addr int, verified text, inline int);
create table hook(func text, addr int, kind text, lua_site text, what text, present int);
create table problem(text text); create table meta(k text primary key, v text);
create index entry_i on entry(kind, id); create index hook_i on hook(func);""")
    db.executemany("insert into entry values(%s)" % ",".join("?" * 13), E)
    db.executemany("insert into hook values(?,?,?,?,?,?)", H)
    db.executemany("insert into problem values(?)", [(p,) for p in problems])
    db.executemany("insert into meta values(?,?)", [("iwd2r", git_head(a.iwd2r)), ("iesdp", git_head(a.iesdp))])
    db.commit(); db.close()
    os.replace(tmp, out)
    for kind in ("action", "trigger", "opcode"):
        allk = {e[1] for e in E if e[0] == kind}; got = {e[1] for e in E if e[0] == kind and e[4]}
        print("%s: ID %d, с веткой движка %d, без ветки %d" % (kind, len(allk), len(got), len(allk) - len(got)))
    print("патчи IEex из site-triage: %d, из них адрес есть в Lua установки: %d" % (len(H), sum(h[5] for h in H)))
    print("замечаний разбора: %d" % len(problems))
    for p in problems[:10]: print("  " + p)
    print("записано: " + out)


if __name__ == "__main__":
    main()
