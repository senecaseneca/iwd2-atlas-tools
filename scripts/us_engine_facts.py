#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""us_engine_facts.py - ТОЛЬКО ЧТЕНИЕ. Из декомпиляции ванильного IWD2 (thierbig/iwd2r) составляет engine_facts.tsv:
что движок делает с номерами опкодов эффектов, триггеров и действий. Нужен только при обновлении iwd2r; результат лежит в репозитории.
  py us_engine_facts.py --iwd2r <папка iwd2r> [--out scripts\\engine_facts.tsv]

Столбцы (разделитель TAB): вид (opcode|trigger|action), номер (триггеры в hex), состояние, подробность, примечание,
имя из комментария кода после case (подсказка для номеров, которых нет в IDS).
  opcode : ok - есть класс эффекта; unsupported - фабрика или ApplyEffect класса пишет "not supported in Icewind II";
           converted - движок заменяет номер другим (в подробности); ieex - добавлен IEex.
  trigger: status - ветка в switch(m_triggerID); event - движок поднимает событие; compare - сравнение номера в коде; ieex.
  action : handled - ветка в switch(m_actionID); stub - ветка есть, но ничего не делает; assert - ветка начинается с
           UTIL_ASSERT(FALSE); meta - выполняется вне switch; ieex.
Чего нет в файле, того в разобранном коде не найдено. Примечания написаны по прочтении кода и перечислены в NOTES."""
import argparse, glob, os, re, subprocess, sys

# Добавленное IEex (IWD2EE, RedChimera/IWD2EE@60de546): ieex_override/IEex_Opcode_Patch.lua, IEex_Action_Patch.lua, IEex_Trigger_Patch.lua
IEEX = [("opcode", 500, "InvokeLua"), ("opcode", 501, "ModifyData"), ("opcode", 502, "ScreenEffects"),
        ("action", 326, "IEex_Lua"), ("trigger", 0x40F9, "IEex_LuaTrigger")]

# Прочитано в коде iwd2r (CGameAIBase::EvaluateStatusTrigger, CInfGame::RestPartyPrivate); в игре не проверено.
NOTES = {
    ("trigger", 0x0088): "гибель члена отряда: движок сообщает об этом всем членам отряда",
    ("trigger", 0x0093): "событие после отдыха: движок поднимает его каждому члену отряда (в BG2 это PartyRested(); старые источники писали «в IWD2 не работает»)",
    ("trigger", 0x407E): "строка против имени текущей области: TRUE, когда имена НЕ совпадают",
    ("trigger", 0x407F): "есть ли предмет (ResRef) у объекта: все личные слоты, без мешков; «только надетое» не проверяется",
    ("trigger", 0x4080): "NumCreature минус размер отряда: равно",
    ("trigger", 0x4081): "NumCreature минус размер отряда: меньше",
    ("trigger", 0x4082): "NumCreature минус размер отряда: больше",
    ("trigger", 0x4083): "таймер боевой музыки области равен числу (150 при запуске, убывает); это не число боёв",
    ("trigger", 0x4084): "таймер боевой музыки области меньше числа; это не число боёв",
    ("trigger", 0x4085): "таймер боевой музыки области больше числа; это не число боёв",
    ("trigger", 0x4086): "флаги типа области AND число",
    ("trigger", 0x4090): "объект - член отряда в слоте портрета N и жив",
    ("trigger", 0x4092): "угол между объектом и целью string1; из-за ошибки в формуле конус всего около 3 градусов",
    ("trigger", 0x40AC): "та же ветка, что CheckSpellState (0x40AD)",
    ("trigger", 0x4089): "Or(): разбирает вычислитель условий, а не триггер",
    ("action", 1): "сам не выполняется: компилятор переносит исполнителя в действие (в BCS номера 1 нет)",
    ("action", 36): "управляет разбором блоков (Continue), действия не выполняет",
    ("action", 127): "назначает исполнителя действий катсцены; собственная ветка пуста",
    ("action", 178): "BreakInstants: код сразу переходит к следующему действию",
    ("action", 207): "по комментарию кода - MoveToPointNoInterrupt [I]",
    ("action", 208): "по комментарию кода - MoveToObjectNoInterrupt [I]",
    ("action", 215): "движение к объекту строем (двойник MoveToObject)",
    ("action", 216): "фамильяр присоединяется",
    ("action", 217): "фамильяр уходит",
    ("action", 218): "автопауза",
    ("action", 220): "по комментарию кода - TakeItemListParty [I]",
    ("action", 223): "снимает с существа всю экипировку (кроме кулака) и быстрые слоты",
    ("action", 224): "отдаёт экипировку отряду",
    ("action", 226): "по комментарию кода - TakeItemListPartyNum [I]",
    ("action", 228): "та же ветка, что CreateCreature (7)",
}
META_ACTIONS = {1, 36, 127, 178}  # выполняются не веткой switch: пустая ветка не значит «не работает»

COMMENT_OR_STRING = r'("(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')|//[^\n]*|/\*.*?\*/'


def read(src):
    files = {}
    for p in sorted(glob.glob(os.path.join(glob.escape(src), "*.cpp")) + glob.glob(os.path.join(glob.escape(src), "*.h"))):
        with open(p, encoding="utf-8", errors="replace") as f: files[os.path.basename(p)] = f.read()
    return files


def blank(s):
    return re.sub(r"[^\n]", " ", s)


def no_comments(t):
    """Комментарии заменены пробелами той же длины: позиции во всех трёх вариантах текста совпадают."""
    return re.sub(COMMENT_OR_STRING, lambda m: m.group(1) or blank(m.group(0)), t, flags=re.S)


def no_strings(t):
    """Содержимое строк и символов заменяется пробелами той же длины: скобки в них не мешают считать блоки."""
    return re.sub(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', lambda m: m.group(0)[0] + " " * (len(m.group(0)) - 2) + m.group(0)[-1], t)


def constants(files):
    raw = {}
    for t in files.values():
        for m in re.finditer(r"^\s*#define\s+(\w+)\s+\(?(0x[0-9A-Fa-f]+|\d+)\)?\s*$", t, re.M): raw[m.group(1)] = m.group(2)
        for m in re.finditer(r"\bconst\s+[\w:]+\s+((?:\w+::)?\w+)\s*=\s*((?:\w+::)?\w+)\s*;", t): raw[m.group(1)] = m.group(2)
    out = {}
    for _ in range(5):
        for k, v in raw.items():
            if k in out: continue
            if v[0].isdigit(): out[k] = int(v, 0)
            elif v in out: out[k] = out[v]
    for k, v in list(out.items()):
        if "::" in k: out.setdefault(k.split("::")[1], v)
    return out


def number(x, consts):
    if re.fullmatch(r"0x[0-9A-Fa-f]+|\d+", x): return int(x, 0)
    return consts.get(x, consts.get(x.split("::")[-1]) if "::" in x else None)


def block(t, i):
    """(начало, конец) блока {...}, открывающегося не раньше позиции i."""
    j = t.index("{", i); d = 0
    for k in range(j, len(t)):
        if t[k] == "{": d += 1
        elif t[k] == "}":
            d -= 1
            if d == 0: return j, k + 1
    raise ValueError("нет закрывающей скобки")


def func_of(t, pos):
    found = None
    for m in re.finditer(r"^[A-Za-z][\w \*&:<>]*?\b(\w+)::(~?\w+)\s*\([^;]*$", t[:pos], re.M): found = m
    return "%s::%s" % (found.group(1), found.group(2)) if found else "?"


def top_labels(t, j, e, consts):
    """Метки case/default самого switch (вложенные пропускаются): [(номер или None, начало, конец метки)]."""
    res, depth = [], 0
    for m in re.finditer(r"[{}]|\bcase\s+([\w:]+)\s*:(?!:)|\bdefault\s*:(?!:)", t[j + 1:e - 1]):
        if m.group(0) == "{": depth += 1
        elif m.group(0) == "}": depth -= 1
        elif depth == 0: res.append((number(m.group(1), consts) if m.group(1) else None, j + 1 + m.start(), j + 1 + m.end()))
    return res


def asserts(seg):
    """Ветка начинается с безусловной проверки UTIL_ASSERT(FALSE): вызов заканчивается ошибкой движка."""
    return bool(re.match(r"\s*\{?\s*UTIL_ASSERT(_MSG)?\s*\(\s*FALSE\b", seg))


def is_stub(seg):
    """Ветка только берёт цель и сразу отвечает ACTION_DONE: действие ничего не делает."""
    return re.sub(r"\b(pTarget|bShare)\s*=[^;]*;|\breturnValue\s*=\s*ACTION_DONE\s*;|\bgoto\s+\w+\s*;|\bbreak\s*;|[{}\s]", "", seg) == ""


def switch_cases(files, code, var, consts):
    """({номер: {функция}}, {номер: имя из комментария после case}, {номер: {функция: заглушка?}}) по всем switch(...var)."""
    out, hints, stubs = {}, {}, {}
    for name, t in code.items():
        for m in re.finditer(r"switch\s*\(\s*[\w>.\-]*%s\s*\)" % var, t):
            j, e = block(t, m.end())
            fn = func_of(t, m.start())
            labels, pending = top_labels(t, j, e, consts), []
            for i, (v, a, b) in enumerate(labels):
                if v is not None:
                    pending.append(v); out.setdefault(v, set()).add(fn)
                    raw = files[name][b:b + 300]
                    h = re.match(r"[^\n]*\n\s*//\s*([A-Z][A-Za-z0-9_]{2,})(?:\s*\([^\n]*)?[ \t]*\n", raw)
                    if h: hints.setdefault(v, h.group(1))
                seg = t[b:labels[i + 1][1] if i + 1 < len(labels) else e - 1]
                if seg.strip():  # непустая ветка: она и есть обработчик всех накопленных меток
                    for k in pending: stubs.setdefault(k, {})[fn] = "пусто" if is_stub(seg) else "assert" if asserts(seg) else ""
                    pending = []
    return out, hints, stubs


def opcodes(plain, code, consts):
    """plain - без комментариев (строки сохранены), code - без комментариев и строк."""
    cpp = plain["CGameEffect.cpp"]; bare = code["CGameEffect.cpp"]
    start = bare.index("CGameEffect* CGameEffect::DecodeEffect(")
    a, b = block(bare, start)
    rows = {}
    for m in re.finditer(r"if\s*\(\s*effect->effectID\s*==\s*(\w+)\s*\|\|\s*effect->effectID\s*==\s*(\w+)\s*\)", bare[a:b]):
        c, d = block(bare, a + m.end())
        repl = re.search(r"effect->effectID\s*=\s*(\w+)\s*;", bare[c:d])
        if repl:
            for n in (m.group(1), m.group(2)): rows[number(n, consts)] = ("converted", str(number(repl.group(1), consts)))
    m = re.search(r"switch\s*\(\s*effect->effectID\s*\)", bare[a:b])
    c, d = block(bare, a + m.end())
    sw, text_of = bare[c:d], cpp[c:d]  # та же часть со строками
    labels = list(re.finditer(r"\b(case\s+([\w:]+)|default)\s*:", sw))
    pending, classes = [], {}
    for i, lab in enumerate(labels):
        end = labels[i + 1].start() if i + 1 < len(labels) else len(sw)
        seg, full = sw[lab.end():end], text_of[lab.end():end]
        n = number(lab.group(2), consts) if lab.group(2) else None
        if n is not None: pending.append(n)
        new = re.search(r"\bnew\s+(\w+)\s*\(", seg)
        rej = re.search(r'"(\w+) game effect not supported in Icewind', full)
        if new:
            for k in pending: classes[k] = new.group(1)
            pending = []
        elif rej:  # фабрика сама отказывает: эффект не создаётся
            for k in pending: rows[k] = ("unsupported", rej.group(1))
            pending = []
        elif seg.strip(" \t\r\n{}"):
            for k in pending: rows[k] = ("unsupported", "фабрика не создаёт эффект")
            pending = []
    allcpp = "\n".join(v for k, v in sorted(plain.items()) if k.endswith(".cpp"))
    for n, cls in classes.items():
        m = re.search(r"\n\w[\w\s\*]*\b%s::ApplyEffect\([^)]*\)[^{;]*\{.*?\n\}[ \t]*\n" % re.escape(cls), allcpp, re.S)
        rows[n] = ("unsupported" if m and "not supported in Icewind" in m.group(0) else "ok", cls)
    if not classes: raise ValueError("фабрика эффектов не разобрана")
    return rows


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--iwd2r", required=True)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "engine_facts.tsv"))
    a = ap.parse_args()
    src = a.iwd2r if os.path.isfile(os.path.join(a.iwd2r, "CGameEffect.cpp")) else os.path.join(a.iwd2r, "src")
    if not os.path.isfile(os.path.join(src, "CGameEffect.cpp")): sys.exit("СТОП: не найден CGameEffect.cpp в " + src)
    files = read(src)
    plain = {k: no_comments(v) for k, v in files.items()}
    code = {k: no_strings(v) for k, v in plain.items()}
    consts = constants(code)
    rev = "?"
    try: rev = subprocess.run(["git", "-C", src, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip() or "?"
    except OSError: pass
    rows = []
    for n, (st, d) in sorted(opcodes(plain, code, consts).items()): rows.append(("opcode", n, st, d))
    status, shint, _ = switch_cases(files, code, "m_triggerID", consts)
    events, compared = {}, {}
    for name, t in code.items():
        for m in re.finditer(r"(?:CAITrigger\s*(?:\w+)?\s*\(|m_triggerID\s*=(?!=))\s*([\w:]+)", t):
            v = number(m.group(1), consts)
            if v: events.setdefault(v, set()).add(func_of(t, m.start()))
        for m in re.finditer(r"m_triggerID\s*[=!]=\s*([\w:]+)", t):
            v = number(m.group(1), consts)
            if v: compared.setdefault(v, set()).add(func_of(t, m.start()))
    for n in sorted(set(status) | set(events) | set(compared)):
        if n in status: rows.append(("trigger", n, "status", ", ".join(sorted(status[n]))))
        if n in events: rows.append(("trigger", n, "event", ", ".join(sorted(events[n]))))
        if n not in status and n not in events: rows.append(("trigger", n, "compare", ", ".join(sorted(compared[n]))))
    actions, ahint, astub = switch_cases(files, code, "m_actionID", consts)
    for n, f in sorted(actions.items()):
        st = astub.get(n, {})
        kind = "meta" if n in META_ACTIONS else "stub" if st and all(v == "пусто" for v in st.values()) else "assert" if st and all(st.values()) else "handled"
        rows.append(("action", n, kind, ", ".join(sorted(x + (" (%s)" % st[x] if st.get(x) else "") for x in f))))
    for kind, n, name in IEEX: rows.append((kind, n, "ieex", name))
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write("# Составлено us_engine_facts.py по thierbig/iwd2r@%s (декомпиляция ванильного IWD2); IEex - по RedChimera/IWD2EE@60de546.\n" % rev)
        f.write("# вид\tномер\tсостояние\tподробность\tпримечание\tимя_из_комментария_кода\n")
        for kind, n, st, detail in rows:
            hint = {"trigger": shint, "action": ahint}.get(kind, {}).get(n, "")
            f.write("\t".join((kind, "0x%04X" % n if kind == "trigger" else str(n), st, detail, NOTES.get((kind, n), ""), "" if hint == "Unnamed" else hint)) + "\n")
    count = lambda k, s: sum(1 for r in rows if r[0] == k and r[2] == s)
    print("engine_facts: опкоды ok %d, unsupported %d, converted %d; триггеры status %d, event %d, compare %d; действия %d, из них пустых %d, с ошибкой %d, вне switch %d -> %s"
          % (count("opcode", "ok"), count("opcode", "unsupported"), count("opcode", "converted"), count("trigger", "status"), count("trigger", "event"), count("trigger", "compare"),
             sum(count("action", x) for x in ("handled", "stub", "assert", "meta")), count("action", "stub"), count("action", "assert"), count("action", "meta"), a.out))


if __name__ == "__main__": main()
