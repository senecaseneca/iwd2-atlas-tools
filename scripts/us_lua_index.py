#!/usr/bin/env python3
"""us_lua_index.py: индекс Lua-файлов игры (override\\*.lua) -> atlas_lua.db. Read-only.
  py us_lua_index.py --game "C:\\Games\\Icewind Dale 2 (ReBuild)" --out C:\\Games\\IWD2_Atlas_Tools\\atlas_lua.db
Таблицы: lua_file(file,size,lines,sha1), lua_func(name,file,line,kind) kind: global|local|field|assign;
         lua_hook(file,line,addr,text) -- строки с адресами 0x00400000..0x00BFFFFF (патчи IEex: кандидаты на подмену функций exe);
         lua_token(token) -- все идентификаторы .lua (>=4 знаков, верхний регистр): для статуса переменной lua_or_table;
         lua_setting(file,key,value) -- переключатели IEex_INI.lua, значения EX_XPCAP.lua (потолок уровня и опыта) и настройки
           компонентов ex_… из IEex_WEIDU.lua (только записанные в одну строку; ключ в верхнем регистре);
         lua_feat(feat,name,file,line,func,how) -- где Lua читает черту существа: how=has (бит), rank (счётчик), ref (по имени ME_…);
           feat -- номер или NULL, если черта названа именем (name);
         lua_src(name,file,line,body) -- тексты функций требований черт Feats_* и Prereq_* (без комментариев);
         lua_featmax(feat,max,file,line) -- таблица IEex_Feats_DefaultMaxPips (сколько рангов у движковой черты без записи B3FEATEX);
         meta. Комментарии --… и --[[…]] при поиске черт и функций требований не читаются. Парсинг построчный (регулярные выражения), не полный Lua-парсер [I]."""
import argparse, hashlib, os, re, sqlite3, sys, time
SCHEMA = "6"
RE_FUNC = [(re.compile(r'^\s*local\s+function\s+([A-Za-z_][\w]*)\s*\('), 'local'),
           (re.compile(r'^\s*function\s+([A-Za-z_][\w\.:]*)\s*\('), 'global'),
           (re.compile(r'^\s*(?:local\s+)?([A-Za-z_][\w\.]*)\s*=\s*function\s*\('), 'assign')]
RE_ADDR = re.compile(r'\b0x([0-9A-Fa-f]{6})\b')
# функция верхнего уровня (код IEex отформатирован: "function X(" и "end" в первой колонке)
RE_TOPFUNC = re.compile(r'^(?:local\s+)?function\s+([\w.:]+)\s*\(|^(?:local\s+)?([\w.]+)\s*=\s*function\s*\(')
CRE_VAR = re.compile(r'creature|sprite|share|source|target|player|attacker|defender|caster|actor', re.I)  # переменная -- существо, а не эффект/анимация
RE_FEATBIT = re.compile(r'bit\.band\(\s*IEex_ReadDword\(\s*(\w+)\s*\+\s*0x(75C|760|764|768)\s*(?:,\s*0x0\s*)?\)\s*,\s*(0x[0-9A-Fa-f]+|\d+)\s*\)')
RE_FEATBYTE = re.compile(r'IEex_Read(?:Signed)?Byte\(\s*(\w+)\s*\+\s*0x([0-9A-Fa-f]{3})\b(?!\s*\+)')
RE_FEATNAME = re.compile(r'ex_feat_name_id\[\s*["\'](\w+)["\']\s*\]')
RE_FEATNAMEBYTE = re.compile(r'IEex_Read(?:Signed)?Byte\(\s*\w+\s*\+\s*0x744\s*\+\s*$')
RE_FEATCALL = re.compile(r'IEex_(GetSpriteFeatCount|GetActorFeatCount|GetFeatCountFromBaseStats|IsFeatTakenInBaseStats|GetSpriteHasFeatAndMeetsRequirements|'
                         r'GetActorHasFeatAndMeetsRequirements)\((?:[^()]|\([^()]*\))*,\s*(\d+)\s*\)|IEex_Call\(\s*0x763150\s*,\s*\{\s*(\d+)\s*\}')
# счётчик ранга в CGameSprite -> черта (смещение = смещение в файле CRE + 0x59C; движковые поля 0x774..0x78D, черты IEex 0x744+id) [F код]
RANK_OFF = {0x774: 39, 0x775: 53, 0x776: 55, 0x777: 38, 0x778: 54, 0x779: 40, 0x77A: 44, 0x77B: 42, 0x77C: 56, 0x77D: 41, 0x77E: 43, 0x77F: 57, 0x780: 69,
            0x781: 4, 0x782: 8, 0x783: 3, 0x784: 60, 0x785: 61, 0x786: 62, 0x787: 63, 0x788: 64, 0x789: 20, 0x78A: 21, 0x78B: 22, 0x78C: 23, 0x78D: 18}
RANK_OFF.update({0x744 + i: i for i in range(75, 112)})


def strip_comments(text):
    """Комментарии Lua заменяются пробелами; переводы строк и строковые литералы остаются."""
    out, i, n = [], 0, len(text)
    blank = lambda t: re.sub(r'[^\n]', ' ', t)
    while i < n:
        c = text[i]
        if c == '-' and text.startswith('--', i):
            m = re.compile(r'\[(=*)\[').match(text, i + 2)
            if m:
                e = text.find(']' + m.group(1) + ']', m.end()); e = n if e < 0 else e + len(m.group(1)) + 2
            else:
                e = text.find('\n', i); e = n if e < 0 else e
            out.append(blank(text[i:e])); i = e; continue
        if c in '"\'':
            j = i + 1
            while j < n and text[j] != c and text[j] != '\n': j += 2 if text[j] == '\\' else 1
            out.append(text[i:j + 1]); i = j + 1; continue
        if c == '[':
            m = re.compile(r'\[(=*)\[').match(text, i)
            if m:
                e = text.find(']' + m.group(1) + ']', m.end()); e = n if e < 0 else e + len(m.group(1)) + 2
                out.append(text[i:e]); i = e; continue
        out.append(c); i += 1
    return ''.join(out)


def feat_reads(code):
    """[(номер|None, имя|'', строка, функция, how)] и [(имя функции требований, строка, текст)] из кода без комментариев."""
    reads, srcs, func, body = [], [], '', None
    for ln, l in enumerate(code.split('\n'), 1):
        m = RE_TOPFUNC.match(l)
        if m:
            func = m.group(1) or m.group(2)
            body = [func, ln, []] if func.startswith(('Feats_', 'Prereq_')) else None
        if body: body[2].append(l.rstrip())
        for m2 in RE_FEATBIT.finditer(l):
            if not CRE_VAR.search(m2.group(1)): continue
            base, mask = (int(m2.group(2), 16) - 0x75C) // 4 * 32, int(m2.group(3), 0)
            reads += [(base + b, '', ln, func, 'has') for b in range(32) if mask >> b & 1]
        for m2 in RE_FEATBYTE.finditer(l):
            o = int(m2.group(2), 16)
            if o in RANK_OFF and CRE_VAR.search(m2.group(1)): reads.append((RANK_OFF[o], '', ln, func, 'rank'))
        for m2 in RE_FEATNAME.finditer(l):
            reads.append((None, m2.group(1), ln, func, 'rank' if RE_FEATNAMEBYTE.search(l[:m2.start()]) else 'ref'))
        for m2 in RE_FEATCALL.finditer(l):
            fid = int(m2.group(2) or m2.group(3))
            reads.append((fid, '', ln, func, 'rank' if m2.group(1) and 'Count' in m2.group(1) else 'has'))
        # конец функции: "end" в первой колонке или однострочная функция
        if func and (re.match(r'end\b', l) or (m and re.search(r'\bend\s*$', l))):
            if body: srcs.append((body[0], body[1], '\n'.join(body[2])))
            func, body = '', None
    return reads, srcs


def feat_max(code):
    """[(номер, максимум рангов, строка)] из таблицы IEex_Feats_DefaultMaxPips = { [n] = m, ... } (код без комментариев)."""
    m = re.search(r'^IEex_Feats_DefaultMaxPips\s*=\s*\{(.*?)\}', code, re.M | re.S)
    if not m: return []
    line = code.count('\n', 0, m.start()) + 1
    return [(int(f), int(v), line) for f, v in re.findall(r'\[\s*(\d+)\s*\]\s*=\s*(\d+)', m.group(1))]


def settings(fn, text):
    """(ключ, значение) из файлов настроек IEex; закомментированные строки не читаются."""
    f = fn.lower()
    if f == 'ieex_ini.lua':
        return [(m.group(1).upper(), m.group(2)) for m in re.finditer(r'^\s*\["(EX_\w+)"\]\s*=\s*(true|false)', text, re.M)]
    if f == 'ex_xpcap.lua':
        return [(m.group(1).upper(), m.group(2)) for m in re.finditer(r'^\s*(level_cap|xp_cap)\s*=\s*(-?\d+)', text, re.M)]
    if f == 'ieex_weidu.lua':     # настройки компонентов: ex_имя = значение в одну строку (таблицы на несколько строк пропускаются)
        return [(m.group(1).upper(), m.group(2)) for m in re.finditer(r'^(ex_\w+)[ \t]*=[ \t]*([^\r\n]*?)[ \t]*(?:--[^\r\n]*)?\r?$', text, re.M)
                if m.group(2) and m.group(2).count('{') == m.group(2).count('}') and len(m.group(2)) <= 300]
    return []


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--game'); ap.add_argument('--out')
    a = ap.parse_args()
    if not (a.game and a.out): sys.exit(__doc__)
    od = os.path.join(a.game, 'override')
    tmp = a.out + '.new'
    if os.path.exists(tmp): os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.executescript("""create table lua_file(file text primary key, size int, lines int, sha1 text);
create table lua_func(name text, file text, line int, kind text);
create table lua_hook(file text, line int, addr text, text text);
create index i_lf on lua_func(name); create index i_lh on lua_hook(addr);
create table lua_token(token text primary key);
create table lua_setting(file text, key text, value text);
create table lua_feat(feat int, name text, file text, line int, func text, how text);
create table lua_src(name text, file text, line int, body text);
create table lua_featmax(feat int, max int, file text, line int);
create index i_lfeat on lua_feat(feat); create index i_lsrc on lua_src(name);
create table meta(k text primary key, v text);""")
    nf = nfun = nh = 0; t0 = time.time()
    for fn in sorted(os.listdir(od)):
        if not fn.lower().endswith('.lua'): continue
        b = open(os.path.join(od, fn), 'rb').read()
        txt = b.decode('cp1251', 'replace').split('\n')
        db.execute('insert into lua_file values(?,?,?,?)', (fn, len(b), len(txt), hashlib.sha1(b).hexdigest())); nf += 1
        for k, v in settings(fn, '\n'.join(txt)):
            db.execute('insert into lua_setting values(?,?,?)', (fn, k, v))
        db.executemany('insert or ignore into lua_token values(?)', ((x.upper(),) for x in re.findall(r'[A-Za-z0-9_]{4,}', '\n'.join(txt))))
        code = strip_comments('\n'.join(txt))
        reads, srcs = feat_reads(code)
        db.executemany('insert into lua_featmax values(?,?,?,?)', [(f, v, fn, ln) for f, v, ln in feat_max(code)])
        db.executemany('insert into lua_feat values(?,?,?,?,?,?)', [(f, nm, fn, ln, func, how) for f, nm, ln, func, how in reads])
        db.executemany('insert into lua_src values(?,?,?,?)', [(nm, fn, ln, body) for nm, ln, body in srcs])
        for i, l in enumerate(txt, 1):
            for rx, kind in RE_FUNC:
                m = rx.match(l)
                if m:
                    db.execute('insert into lua_func values(?,?,?,?)', (m.group(1), fn, i, kind)); nfun += 1; break
            for m in RE_ADDR.finditer(l):
                v = int(m.group(1), 16)
                if 0x400000 <= v <= 0xBFFFFF:
                    db.execute('insert into lua_hook values(?,?,?,?)', (fn, i, m.group(1).upper(), l.strip()[:160])); nh += 1
    db.execute("insert into meta values('schema',?)", (SCHEMA,)); db.commit(); db.close()
    bak = r'C:\Games\IWD2_Atlas_Backups'
    if os.path.exists(a.out) and os.path.isdir(bak):
        import shutil; shutil.copy2(a.out, os.path.join(bak, os.path.basename(a.out) + '.' + time.strftime('%Y%m%d_%H%M%S')))
    os.replace(tmp, a.out)
    db = sqlite3.connect(a.out)
    nfr, nsr = db.execute('select count(*) from lua_feat').fetchone()[0], db.execute('select count(distinct name) from lua_src').fetchone()[0]
    db.close()
    print('Lua: файлов %d; функций %d; строк с адресами exe %d; чтений черт %d, функций требований %d; %.1f с' % (nf, nfun, nh, nfr, nsr, time.time() - t0))


if __name__ == '__main__':
    main()
