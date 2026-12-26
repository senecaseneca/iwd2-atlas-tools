#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""us_inventory.py - ТОЛЬКО ЧТЕНИЕ игры. atlas_inv.db: все экземпляры ресурсов (копия в BIF и копия в override) с размером и sha1.
Действующим считается override поверх BIF [I]. Заодно один хеш на весь список override (все файлы, не только данные).

  py repo\\scripts\\us_inventory.py --game "C:\\Games\\Icewind Dale 2 (ReBuild)" --out <папка>\\atlas_inv.db
"""
import argparse, hashlib, os, sqlite3, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import us_key_index
from us_bcs_parse import ci_path, read_bif

TYPES = ("2DA", "ARE", "BCS", "CRE", "DLG", "EFF", "IDS", "ITM", "PRO", "SPL", "STO", "VVC", "WMP")


def sha1(b): return hashlib.sha1(b).hexdigest()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--game", required=True); ap.add_argument("--out", required=True); a = ap.parse_args()
    key = ci_path(a.game, "chitin.key"); od = os.path.join(a.game, "override")
    if not key or not os.path.isdir(od): raise SystemExit("СТОП: нет chitin.key или override в " + a.game)
    rows, bad = [], []
    bifs = {}
    for r, t, b, i in us_key_index.parse(key):
        if t in TYPES: bifs.setdefault(b, []).append((r, t, i))
    for b, lst in sorted(bifs.items()):
        p = ci_path(a.game, b)
        data, err = read_bif(p, [i for r, t, i in lst]) if p else ({}, "нет файла " + b)
        if err: bad.append(err)
        for r, t, i in lst:
            d = data.get(i)
            rows.append((r, t, "BIF", None if d is None else len(d), None if d is None else sha1(d), b))
    whole = hashlib.sha1(); n_over = 0
    for f in sorted(os.listdir(od), key=str.lower):
        p = os.path.join(od, f)
        if not os.path.isfile(p): continue
        with open(p, "rb") as h: d = h.read()
        s = sha1(d); n_over += 1
        whole.update(("%s\t%d\t%s\n" % (f.upper(), len(d), s)).encode("utf-8", "surrogateescape"))
        r, t = os.path.splitext(f.upper())
        if t[1:] in TYPES: rows.append((r, t[1:], "override", len(d), s, "override/" + f))
    backups = []   # копии WeiDU: состояние файла ДО установки компонента
    broot = os.path.join(a.game, "weidu_external", "backup")
    for dp, _, fs in os.walk(broot):
        for f in fs:
            r, t = os.path.splitext(f.upper())
            if t[1:] not in TYPES: continue
            with open(os.path.join(dp, f), "rb") as h: d = h.read()
            parts = os.path.relpath(dp, broot).split(os.sep)
            backups.append((r, t[1:], parts[0], parts[1] if len(parts) > 1 else "", len(d), sha1(d), os.path.join(dp, f)))
    tmp = a.out + ".tmp"
    if os.path.exists(tmp): os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.executescript("""create table instance(resref text, type text, layer text, size int, sha1 text, src text);
create table meta(k text primary key, v text); create table backup(resref text, type text, mod text, comp text, size int, sha1 text, path text); create index inst_i on instance(resref, type);
create view resource as select resref, type,
  case when sum(layer='override')>0 then 'override' else 'BIF' end as active,
  sum(layer='BIF') as bif_copies, sum(layer='override') as override_copies,
  case when sum(layer='override')=0 or sum(layer='BIF')=0 then ''
       when sum(layer='BIF' and sha1 is null)>0 then '?'
       when count(distinct sha1)=1 then 'same' else 'differs' end as vs_bif
  from instance group by resref, type;""")
    db.executemany("insert into instance values(?,?,?,?,?,?)", rows)
    db.executemany("insert into backup values(?,?,?,?,?,?,?)", backups)
    db.executemany("insert into meta values(?,?)", [("game", a.game), ("built", time.strftime("%Y-%m-%d %H:%M:%S")), ("override_files", str(n_over)), ("override_sha1", whole.hexdigest())])
    db.commit()
    print("копий WeiDU до изменения: %d (модов %d)" % (len(backups), len({b[2] for b in backups})))
    print("экземпляров %d; файлов в override %d; хеш override %s" % (len(rows), n_over, whole.hexdigest()[:12]))
    print("тип: всего | только BIF | только override | копия совпадает с BIF | отличается | не прочитано")
    for r in db.execute("select type, count(*), sum(active='BIF'), sum(active='override' and bif_copies=0), sum(vs_bif='same'), sum(vs_bif='differs'), sum(vs_bif='?') from resource group by type order by type"):
        print("%s: %s" % (r[0], " | ".join(str(x) for x in r[1:])))
    for e in bad[:5]: print("  не прочитано: " + e)
    db.close(); os.replace(tmp, a.out)
    print("записано: " + a.out)


if __name__ == "__main__":
    main()
