#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""us_dlg_diff.py СТАРЫЙ.dlg НОВЫЙ.dlg - что изменилось по состояниям и репликам. Только чтение.
  --game <папка> добавляет тексты из dialog.tlk; --out <файл> пишет отчёт в UTF-8."""
import argparse, contextlib, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import us_dlg_parse as P


def load(path):
    with open(path, "rb") as f: st, tr, _ = P.parse_dlg(f.read())
    states = {}
    for i, sref, ft, ntr, trig, ti in st:
        rows = []
        for t in tr[ft:ft + ntr]:
            nxt = "конец" if t["end"] else "%s:%s" % (t["next_dlg"], t["next_state"])
            rows.append((t["text"], t["journal"], " ; ".join(t["trig"].split("\r\n")).strip(" ;"), " ; ".join(t["act"].split("\r\n")).strip(" ;"), nxt))
        states[i] = (sref, " ; ".join(trig.split("\r\n")).strip(" ;"), ti, rows)
    return states


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("old"); ap.add_argument("new"); ap.add_argument("--game"); ap.add_argument("--out"); a = ap.parse_args()
    A, B = load(a.old), load(a.new)
    refs = {x for S in (A, B) for s in S.values() for x in [s[0]] + [r[0] for r in s[3]] + [r[1] for r in s[3]] if x >= 0}
    T = P.read_tlk(a.game, refs) if a.game else {}
    say = lambda x: " «%s»" % T[x] if x in T else " (strref %d)" % x
    order = lambda S: [i for i, s in sorted(S.items(), key=lambda kv: kv[1][2]) if s[2] >= 0]

    def line(sign, r):
        text, journal, trig, act, nxt = r
        print("  %s реплика%s%s%s -> %s%s" % (sign, say(text) if text >= 0 else " (без текста)", " если [%s]" % trig if trig else "",
                                             " делает [%s]" % act if act else "", nxt, "; журнал" + say(journal) if journal > 0 else ""))

    def report():
        print("# Сравнение %s -> %s" % (a.old, a.new))
        print("состояний %d -> %d; порядок входа был %s, стал %s\n" % (len(A), len(B), order(A), order(B)))
        changed = 0
        for i in sorted(set(A) | set(B)):
            o, n = A.get(i), B.get(i)
            if o and n and o[0] == n[0] and o[1] == n[1] and o[3] == n[3]: continue
            changed += 1
            s = n or o
            print("## S%d %s%s" % (i, "добавлено" if not o else "удалено" if not n else "изменено", say(s[0])))
            if o and n and o[1] != n[1]: print("  условие входа: [%s] -> [%s]" % (o[1], n[1]))
            elif s[1]: print("  условие входа: [%s]" % s[1])
            old, new = (o[3] if o else []), (n[3] if n else [])
            for r in old:
                if r not in new: line("-", r)
            for r in new:
                if r not in old: line("+", r)
        print("\nизменённых состояний: %d" % changed)

    if a.out:
        with open(a.out, "w", encoding="utf-8") as f, contextlib.redirect_stdout(f): report()
        print("записано: " + a.out)
    else: report()


if __name__ == "__main__":
    main()
