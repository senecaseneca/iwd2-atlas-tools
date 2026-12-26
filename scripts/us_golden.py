#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ctx.py golden: прогон контрольных вопросов приёмки (scripts/golden.tsv). Пишет отчёт в stdout, базы только читает."""
import os, re, subprocess, sys, tempfile


def load(f):
    out = []
    with open(f, encoding="utf-8") as h:
        for line in h:
            if line.strip() and not line.startswith("#"): out.append(line.rstrip("\n").split("\t"))
    return out


def show(d, questions=None):
    here = os.path.dirname(os.path.abspath(__file__))
    rows = load(questions or os.path.join(here, "golden.tsv"))
    res, bad = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for i, (qid, basis, cmd, question, expect) in enumerate(rows):
            out = os.path.join(tmp, "%d.txt" % i)
            p = subprocess.run([sys.executable, os.path.join(here, "ctx.py"), "--dir", d, "--out", out] + cmd.split(), capture_output=True, text=True, errors="replace")
            text = open(out, encoding="utf-8").read() if os.path.isfile(out) else ""
            missing = [x for x in expect.split(" && ") if not re.search(x, text)]
            ok = p.returncode == 0 and not missing
            res.append((qid, "да" if ok else "НЕТ", basis, cmd, question))
            if not ok: bad.append((qid, cmd, p.returncode, missing, (p.stderr.strip().splitlines() or [""])[-1]))
    print("# Контрольные вопросы: пройдено %d из %d\n" % (len(rows) - len(bad), len(rows)))
    print("«Да» значит: в ответе команды есть ожидаемые строки. Это не проверка в игре. Основание «только база» - ожидание взято из самих баз и ловит лишь изменение ответа.\n")
    print("| № | пройден | основание | команда | вопрос |\n|---|---|---|---|---|")
    for r in res: print("| %s | %s | %s | `%s` | %s |" % r)
    for qid, cmd, code, missing, err in bad:
        print("\n## %s: %s\n- код возврата %d%s" % (qid, cmd, code, "; " + err if err else ""))
        for m in missing: print("- в ответе нет: `%s`" % m)
