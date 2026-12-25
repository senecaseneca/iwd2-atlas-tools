#!/usr/bin/env python3
"""us_are_parse.py: ARE V9.1 из игры (override поверх BIF) -> atlas_are.db.
Read-only по игре. Запуск:
  py us_are_parse.py --game "C:\\Games\\Icewind Dale 2 (ReBuild)" --out C:\\Games\\IWD2_Atlas_Tools\\atlas_are.db
Таблицы: are_file(res,layer,has_bif,size,ver,n_actors,err,lvl2,lvl3,script) -- script = скрипт области, resref по смещению 0xA4 (NONE/пусто -> ''); lvl2/lvl3 = байты заголовка 0x54/0x55 (пороги среднего уровня партии для уровней области 2/3, iwd2r CGameArea::Unmarshal) [F код T3]; вид v_are_actor (area_diff_mask, sp_l1..3), are_actor(area,idx,name,x,y,flags,diff,cre,dialog,emb_off,emb_size),
         are_script(area,idx,name,cre,src,off,slot,script) -- src 'actor' (слоты записи актёра ARE) или 'embedded' (слоты встроенного CRE).
are_item -- содержимое контейнеров; are_region / are_door / are_container -- объекты области; их скрипты попадают и в are_script (src 'region'|'door'|'container', idx -- номер объекта своего вида).
Регионы: 0x6C/0x6A, запись 0xC4, скрипт +0x7C; контейнеры: 0x80/0x84, запись 0xC0, скрипт +0x48; двери: 0xB8/0xB4, запись 0xC8, скрипт +0x80 [IESDP are_v9.1].
Смещения: заголовок 0x64 (актёры, dword), 0x68 (число, word); запись 0x110; диалог +0x48; слоты скриптов +0x50..+0x78 и +0x90;
CRE +0x80; встроенный CRE +0x88 (смещение, размер) [F, IESDP ARE V9.1 + legacy 53_parse_are_actors.py].
Имена слотов актёра (override/special3/special2/combat/movement/team/special1) взяты из legacy-парсера -- [?] по смещениям."""
import argparse, os, sqlite3, struct, sys, time
SCHEMA = "7"
ACT_SLOTS = [(0x50, 'override'), (0x58, 'special3'), (0x60, 'special2'), (0x68, 'combat'), (0x70, 'movement'), (0x78, 'team'), (0x90, 'special1')]
CRE_SLOTS = [(0x274, 'override'), (0x27C, 'special2'), (0x284, 'combat'), (0x28C, 'special3'), (0x294, 'movement'), (0x1AC, 'team'), (0x1B4, 'special1')]


def res8(b, o):
    r = b[o:o + 8].split(b'\0')[0]
    try: return r.decode('ascii').upper()
    except Exception: return '?BAD?'


def area_script(b):
    s = res8(b, 0xA4)
    return '' if s == 'NONE' else s


def parse_are(res, b):
    """-> (ver, actors[list], scripts[list]) ; бросает ValueError"""
    if len(b) < 0x6C or b[:4] != b'AREA': raise ValueError('не ARE')
    ver = b[4:8].decode('ascii', 'replace')
    if ver != 'V9.1': raise ValueError('версия ' + ver)
    off, = struct.unpack_from('<I', b, 0x64); cnt, = struct.unpack_from('<H', b, 0x68)
    acts, scr = [], []
    for i in range(cnt):
        o = off + i * 0x110
        if o + 0x110 > len(b): raise ValueError('обрыв на актёре %d' % i)
        name = b[o:o + 32].split(b'\0')[0].decode('cp1251', 'replace')
        x, y = struct.unpack_from('<HH', b, o + 0x20); fl, = struct.unpack_from('<I', b, o + 0x28)
        eo, es = struct.unpack_from('<II', b, o + 0x88)
        cre = res8(b, o + 0x80)
        acts.append((res, i, name, x, y, fl, b[o + 0x2F], cre, res8(b, o + 0x48), eo if es else 0, es))
        for so, sn in ACT_SLOTS:
            s = res8(b, o + so)
            if s and s != 'NONE': scr.append((res, i, name, cre, 'actor', so, sn, s))
        if es and eo + es <= len(b) and b[eo:eo + 4] == b'CRE ':
            c = b[eo:eo + es]
            for so, sn in CRE_SLOTS:
                if so + 8 <= len(c):
                    s = res8(c, so)
                    if s and s != 'NONE': scr.append((res, i, name, cre, 'embedded', so, sn, s))
    return ver, acts, scr


def parse_objects(res, b):
    """Регионы, двери, контейнеры ARE V9.1 [IESDP]. -> (regions, doors, containers, scripts); бросает ValueError."""
    txt = lambda o, n: b[o:o + n].split(b'\0')[0].decode('cp1251', 'replace')
    ref = lambda o: '' if res8(b, o) == 'NONE' else res8(b, o)
    u16 = lambda o: struct.unpack_from('<H', b, o)[0]
    u32 = lambda o: struct.unpack_from('<I', b, o)[0]
    out, scr = {'region': [], 'door': [], 'container': []}, []
    for kind, off, cnt, size, so in (('region', u32(0x6C), u16(0x6A), 0xC4, 0x7C), ('door', u32(0xB8), u32(0xB4), 0xC8, 0x80), ('container', u32(0x80), u16(0x84), 0xC0, 0x48)):
        if cnt and off + cnt * size > len(b): raise ValueError('%s за файлом: %d x 0x%X от 0x%X' % (kind, cnt, size, off))
        for i in range(cnt):
            o = off + i * size; name = txt(o, 32); s = ref(o + so)
            if kind == 'region':
                out[kind].append((res, i, name, u16(o + 0x20), ref(o + 0x38), txt(o + 0x40, 32), u32(o + 0x60), u16(o + 0x6C), ref(o + 0x74), s))
            elif kind == 'door':
                out[kind].append((res, i, name, txt(o + 0x20, 8), u32(o + 0x28), u16(o + 0x70), ref(o + 0x78), s, ref(o + 0xB8)))
            else:
                out[kind].append((res, i, name, u16(o + 0x24), u32(o + 0x28), u16(o + 0x30), ref(o + 0x78), s, txt(o + 0x58, 32)))
            if s: scr.append((res, i, name, '', kind, so, 'script', s))
    return out['region'], out['door'], out['container'], scr


def parse_items(res, b):
    """Предметы в контейнерах (кучи на земле -- тоже контейнеры): таблица 0x88 (dword) / 0x86 (word), запись 0x14; контейнер: первый 0x40, число 0x44 [IESDP are_v9.1].
    cont_idx = -1, если запись не принадлежит ни одному контейнеру."""
    cnt, off = struct.unpack_from('<HI', b, 0x86)
    if cnt == 0: return []
    if off + cnt * 0x14 > len(b): raise ValueError('предметы за файлом: %d x 0x14 от 0x%X' % (cnt, off))
    coff, = struct.unpack_from('<I', b, 0x80); ccnt, = struct.unpack_from('<H', b, 0x84)
    if ccnt and coff + ccnt * 0xC0 > len(b): raise ValueError('контейнеры за файлом')
    owner = {}
    for c in range(ccnt):
        first, n = struct.unpack_from('<II', b, coff + c * 0xC0 + 0x40)
        for k in range(first, min(first + n, cnt)): owner[k] = c
    out = []
    for i in range(cnt):
        o = off + i * 0x14
        q1, q2, q3, fl = struct.unpack_from('<HHHI', b, o + 0x0A)
        out.append((res, owner.get(i, -1), i, res8(b, o), q1, q2, q3, fl))
    return out


def parse_spawn(res, b):
    """Точки случайного спавна: смещение 0x70 (dword), число 0x74 (dword), запись 0xC8 байт (iwd2r CAreaFileRandomMonsterSpawningPoint; 0x64 -- начало CAreaFileOffsets) [F код T3, I по данным]."""
    off, cnt = struct.unpack_from('<II', b, 0x70); sp = []; cr = []
    if cnt == 0: return sp, cr
    if off + cnt * 0xC8 > len(b): raise ValueError('спавн за файлом: %d x 0xC8 от 0x%X' % (cnt, off))
    for i in range(cnt):
        o = off + i * 0xC8
        name = b[o:o + 32].split(b'\0')[0].decode('cp1251', 'replace')
        x, y = struct.unpack_from('<HH', b, o + 0x20)
        num, dif, rate, fl, life, hunt, foll, maxt, act, tod, pd, pn, freq, cd = struct.unpack_from('<HHHHIHHHHIHHII', b, o + 0x74)
        w = list(b[o + 0x98:o + 0xA2])
        sp.append((res, i, name, x, y, num, dif, rate, fl, life, hunt, foll, maxt, act, tod, pd, pn, freq, cd))
        for k in range(10):
            r = res8(b, o + 0x24 + k * 8)
            if r: cr.append((res, i, k, r, w[k]))
    return sp, cr


def parse_rest(res, b):
    """Случайная встреча при отдыхе: смещение 0xD0 (dword), запись 0xE4 Б (iwd2r CAreaFileRestEncounter) [F код T3]."""
    off, = struct.unpack_from('<I', b, 0xD0)
    if off == 0: return None, []
    if off + 0xE4 > len(b): raise ValueError('rest за файлом 0x%X' % off)
    name = b[off:off + 32].split(b'\0')[0].decode('cp1251', 'replace')
    num, dif, life, hunt, foll, maxt, act, pd, pn, fl = struct.unpack_from('<HHIHHHHHHH', b, off + 0x98)
    w = list(b[off + 0xAE:off + 0xB8]); cr = []
    for k in range(10):
        r = res8(b, off + 0x48 + k * 8)
        if r: cr.append((res, k, r, w[k], struct.unpack_from('<i', b, off + 0x20 + k * 4)[0]))
    return (res, name, num, dif, life, hunt, foll, maxt, act, pd, pn, fl), cr


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--game'); ap.add_argument('--out'); ap.add_argument('--only')
    a = ap.parse_args()
    if not (a.game and a.out): sys.exit(__doc__)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import us_key_index, us_bcs_parse as bp
    kres = us_key_index.parse(os.path.join(a.game, 'chitin.key'))
    jobs, bifs = {}, {}
    for r, e, b, i in kres:
        if e == 'ARE': bifs.setdefault(b, []).append((r, i))
    for b, lst in bifs.items():
        for r, i in lst: jobs[r] = ['BIF', (b, i), 1]
    od = os.path.join(a.game, 'override')
    for fn in os.listdir(od):
        if fn.lower().endswith('.are'):
            r = os.path.splitext(fn)[0].upper(); had = r in jobs
            jobs[r] = ['override', os.path.join(od, fn), 1 if had else 0]
    if a.only:
        keep = {x.strip().upper() for x in a.only.split(',')}; jobs = {k: v for k, v in jobs.items() if k in keep}
    tmp = a.out + '.new'
    if os.path.exists(tmp): os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.executescript("""
create table are_file(res text primary key, layer text, has_bif int, size int, ver text, n_actors int, err text, lvl2 int, lvl3 int, script text);
create table are_actor(area text, idx int, name text, x int, y int, flags int, diff int, cre text, dialog text, emb_off int, emb_size int);
create table are_spawn(area text, idx int, name text, x int, y int, n_cre int, difficulty int, rate int, flags int, lifespan int, hunt int, follow int, max_type int, activated int, tod int, prob_day int, prob_night int, frequency int, countdown int);
create table are_spawn_cre(area text, idx int, slot int, cre text, weight int);
create table are_rest(area text, name text, n_cre int, difficulty int, lifespan int, hunt int, follow int, max_type int, activated int, prob_day int, prob_night int, flags int);
create table are_rest_cre(area text, slot int, cre text, weight int, strref int);
create table are_script(area text, idx int, name text, cre text, src text, off int, slot text, script text);
create table are_region(area text, idx int, name text, type int, dest text, entrance text, flags int, trapped int, key_item text, script text);
create table are_door(area text, idx int, name text, door_id text, flags int, trapped int, key_item text, script text, dialog text);
create table are_container(area text, idx int, name text, type int, flags int, trapped int, key_item text, script text, owner text);
create table are_item(area text, cont_idx int, idx int, item text, q1 int, q2 int, q3 int, flags int);
create index i_as on are_script(script); create index i_aa on are_actor(cre);
create table meta(k text primary key, v text);
create view v_are_actor as select a.*, a.diff area_diff_mask,
  (a.diff&1)!=0 sp_l1, (a.diff&2)!=0 sp_l2, (a.diff&4)!=0 sp_l3, f.lvl2, f.lvl3 from are_actor a left join are_file f on f.res=a.area;""")
    cache = {}; t0 = time.time(); nerr = 0
    for b, lst in bifs.items():
        p = bp.ci_path(a.game, b)
        if not p: print('нет BIF:', b); continue
        d, e = bp.read_bif(p, [i for r, i in lst if jobs.get(r, [0, 0])[1] == (b, i)])
        if e: print(e)
        cache[b] = d
    tot = ts = 0
    for r, (lay, src, hb) in sorted(jobs.items()):
        data = cache.get(src[0], {}).get(src[1]) if lay == 'BIF' else open(src, 'rb').read()
        if data is None:
            db.execute('insert into are_file(res,layer,has_bif,size,ver,n_actors,err) values(?,?,?,?,?,?,?)', (r, lay, hb, 0, '', 0, 'нет данных в BIF')); nerr += 1; continue
        try:
            ver, acts, scr = parse_are(r, data)
        except ValueError as e:
            db.execute('insert into are_file(res,layer,has_bif,size,ver,n_actors,err) values(?,?,?,?,?,?,?)', (r, lay, hb, len(data), '', 0, str(e))); nerr += 1; continue
        db.execute('insert into are_file values(?,?,?,?,?,?,?,?,?,?)', (r, lay, hb, len(data), ver, len(acts), '', data[0x54], data[0x55], area_script(data)))
        db.executemany('insert into are_actor values(?,?,?,?,?,?,?,?,?,?,?)', acts)
        try: sps, scs = parse_spawn(r, data)
        except ValueError as e: sps, scs = [], []; print('спавн', r, e); nerr += 1
        try: rr, rc = parse_rest(r, data)
        except ValueError as e: rr, rc = None, []; print('rest', r, e); nerr += 1
        try: regs, doors, conts, oscr = parse_objects(r, data)
        except (ValueError, struct.error) as e: regs, doors, conts, oscr = [], [], [], []; print('объекты', r, e); nerr += 1
        db.executemany('insert into are_region values(?,?,?,?,?,?,?,?,?,?)', regs)
        db.executemany('insert into are_door values(?,?,?,?,?,?,?,?,?)', doors)
        db.executemany('insert into are_container values(?,?,?,?,?,?,?,?,?)', conts)
        scr = scr + oscr
        try: db.executemany('insert into are_item values(?,?,?,?,?,?,?,?)', parse_items(r, data))
        except (ValueError, struct.error) as e: print('предметы', r, e); nerr += 1
        if rr: db.execute('insert into are_rest values(?,?,?,?,?,?,?,?,?,?,?,?)', rr)
        db.executemany('insert into are_rest_cre values(?,?,?,?,?)', rc)
        db.executemany('insert into are_spawn values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', sps); db.executemany('insert into are_spawn_cre values(?,?,?,?,?)', scs)
        db.executemany('insert into are_script values(?,?,?,?,?,?,?,?)', scr)
        tot += len(acts); ts += len(scr)
    no = {k: db.execute('select count(*) from are_' + k).fetchone()[0] for k in ('region', 'door', 'container')}
    ns = db.execute("select count(*) from are_script where src in ('region','door','container')").fetchone()[0]
    print('объекты: регионов %d, дверей %d, контейнеров %d; из них со скриптом %d; предметов в контейнерах %d' % (no['region'], no['door'], no['container'], ns, db.execute('select count(*) from are_item').fetchone()[0]))
    db.execute("insert into meta values('schema',?)", (SCHEMA,)); db.commit(); db.close()
    bak = r'C:\Games\IWD2_Atlas_Backups'
    if os.path.exists(a.out) and os.path.isdir(bak):
        import shutil; shutil.copy2(a.out, os.path.join(bak, os.path.basename(a.out) + '.' + time.strftime('%Y%m%d_%H%M%S')))
    os.replace(tmp, a.out)
    print('ARE: %d (BIF %d, override %d); актёров %d; записей скриптов %d; ошибок %d; %.1f с' % (
        len(jobs), sum(1 for v in jobs.values() if v[0] == 'BIF'), sum(1 for v in jobs.values() if v[0] == 'override'), tot, ts, nerr, time.time() - t0))


if __name__ == '__main__':
    main()
