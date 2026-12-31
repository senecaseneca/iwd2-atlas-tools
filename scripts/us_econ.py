#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ctx.py econ [ПРЕДМЕТ|МАГАЗИН] [--in МАГАЗИН] [--price N] [--type T] [--cha N] [--rep N] [--merc] [--party N]:
цены в магазинах, где предмет продаётся и лежит, сколько золота проходит через отряд по частям игры. Базы только читает.

Правила взяты из кода движка (iwd2r b3c27f3c2, уровень доверия T3); в игре сверены только цены покупки у Освальда (31.12):
  покупка  = база x M / 100; M = наценка магазина x (REPMODST[репутация] + CHRMODST[Харизма]) / 100, минус 5 за Mercantile, не ниже 0;
             чья Харизма и Mercantile [?]: по реконструкции кода (CScreenStore::StartStore) - последнего по портретам героя в области
             торговца, но перестановка портретов в игре цену не изменила и расчёт сходится с Харизмой открывшего лавку;
             «Учтивая магократия» (IEex, MEMAGOCR): открывшему лавку +6 Харизмы. Описание обещает это только у волшебников и колдунов,
             код класс торговца не проверяет;
  продажа = база x (5 за Mercantile + X) / 100; неопознанное - 1. X у самоцветов, колец, амулетов и типа 70 - весь процент выкупа;
             у остального - процент выкупа минус падение за каждую такую штуку в запасе магазина, но не ниже 20; бесконечный запас - 20;
  база     = цена ITM x стопка; у предмета с зарядами - x осталось / всего;
  добыча   = при смерти существа на землю падают предметы из его слотов с битом Movable 0x04 и его золото;
             запись предмета в CRE без слота движок не загружает (CGameSpriteEquipment::Unmarshal);
  MISC07   = usage1 + случайное 0..usage2-1 (usage1 = 0 даёт 1);
  RT_NORM / RT_FURY (HoF): ключ заменяется случайной записью своей строки, последняя запись не выпадает (если записей больше одной)."""
import collections, math, re, sys
import atlas_build as B
import us_xp as X

TARGET = r'((?:[^,()]|\([^()]*\))+)'      # имя цели или вызов вроде LastTalkedToBy(Myself)
GIC = re.compile(r'GiveItemCreate\("([^"]+)",\s*' + TARGET + r',\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\)', re.I)
GI = re.compile(r'(?<![A-Za-z])GiveItem\("([^"]+)",\s*' + TARGET + r'\)', re.I)
TAKE = re.compile(r'TakePartyItem(?:Num|All)?\("([^"]+)"', re.I)
TG = re.compile(r'TakePartyGold\((\d+)\)', re.I)
INC = re.compile(r'IncrementGlobal\("([^"]+)",\s*"(?:GLOBAL|LOCALS)",\s*(-?\d+)\)', re.I)
CSM = re.compile(r'ChangeStoreMarkup\("([^"]+)",\s*(\d+),\s*(\d+),\s*(\d+)\)', re.I)
SG = X.SG
JEWEL = (34, 10, 1, 70)          # продаются по полному проценту выкупа
TIERS = "LMRVVVVV"               # ступени строк сокровищ для записей UP
GOLD = "MISC07"
STORE_KIND = {0: "лавка", 1: "таверна", 2: "гостиница", 3: "храм", 4: "сумка или контейнер"}
# коды типов предмета: IESDP ITM V2.0, Header Item Type
TYPES = {0: "разное", 1: "амулет", 2: "доспех", 3: "пояс", 4: "сапоги", 5: "стрелы", 6: "наручи или перчатки", 7: "шлем", 8: "ключ",
         9: "зелье", 10: "кольцо", 11: "свиток", 12: "щит", 13: "еда", 14: "пули", 15: "лук", 16: "кинжал", 17: "булава", 18: "праща",
         19: "короткий меч", 20: "меч", 21: "молот", 22: "моргенштерн", 23: "цеп", 24: "дротики", 25: "топор", 26: "посох", 27: "арбалет",
         28: "рукопашное", 29: "копьё", 30: "алебарда", 31: "болты", 32: "плащ или роба", 33: "золото", 34: "самоцвет", 35: "жезл",
         36: "контейнер", 37: "книга", 41: "баклер", 44: "дубина", 46: "ключ", 47: "большой щит", 49: "средний щит", 50: "записка",
         51: "жезл-скипетр", 53: "малый щит", 57: "двуручный меч", 59: "шкура", 60: "кожаный доспех", 61: "проклёпанный доспех",
         62: "кольчуга", 63: "пластинчатый доспех (splint)", 64: "полулаты", 65: "латы", 66: "доспех из шкур", 67: "роба",
         68: "чешуйчатый доспех", 69: "полуторный меч", 70: "шарф", 71: "еда", 72: "головной убор", 73: "перчатки"}
KIND = {"foe": "выпадает с врага", "cont": "лежит в контейнере", "quest": "дают в диалоге"}


def num(v): return X.num(round(v))


def type_name(t): return "%s (тип %d)" % (TYPES[t], t) if t in TYPES else "тип %d" % t


def part(area): return area[:3] + "xxx" if area else "-"


def buy_value(base, markup, rep_mod, cha_mod, merc):
    """CStore::GetItemBuyValue + CRuleTables::AdjustStoreMarkup."""
    m = markup * (rep_mod + cha_mod) // 100
    if merc: m = max(0, m - 5)
    return max(1, m * base // 100)


def sell_value(base, price, markdown, add_markdown, units, infinite, itype, merc, identified=True):
    """CStore::GetItemSellValue. units - сколько таких штук уже в запасе магазина."""
    if not identified: return 1
    if price <= 0: return 0
    if itype in JEWEL: md = markdown
    elif infinite: md = 20
    else: md = max(20, markdown - units * add_markdown)
    return max(1, base * ((5 if merc else 0) + md) // 100)


def upgrade(key, entry):
    """CRuleTables::sub_5461E0: строка x_L с записью UP/UP2/UP3 переходит в x_M, x_R, x_V."""
    if len(key) > 2 and key[-2] == "_" and len(entry) > 1:
        t = TIERS.find(key[-1])
        last = entry[-1]
        if t >= 0:
            if last == "P":
                if len(entry) > 2: return key
                steps = 1
            elif last in "123": steps = int(last)
            else: return key
            if key[-1] != TIERS[steps + t]: return key[:-1] + TIERS[steps + t]
    return key


def expand(table, key, depth=0):
    """CRuleTables::sub_5463E0: ключ сокровищ -> {RESREF: вероятность}. Не ключ - сам себя."""
    row = table.get(key)
    if row is None: return {key: 1.0}
    if depth > 8: return {}
    n = 0
    for x, e in enumerate(row):
        if not e or e == "*": break
        n = x
    picks = row[:n] if n else row[:1]
    out = collections.defaultdict(float)
    for e in picks:
        if len(e) > 1 and e[:2] == "UP":
            up = upgrade(key, e)
            sub = expand(table, up, depth + 1) if up != key else {}
        elif not e or e in ("*", "NO_DROP"): sub = {}
        else: sub = expand(table, e, depth + 1)
        for r, q in sub.items(): out[r] += q / len(picks)
    return dict(out)


def gold_amount(u1, u2):
    """Сумма монеты MISC07: (меньше всего, в среднем, больше всего)."""
    if u1 == 0: return (1, 1, 1)
    if u2: return (u1, u1 + (u2 - 1) / 2.0, u1 + u2 - 1)
    return (u1, u1, u1)


class Union:
    def __init__(self): self.p = {}

    def find(self, k):
        self.p.setdefault(k, k)
        while self.p[k] != k: self.p[k] = self.p[self.p[k]]; k = self.p[k]
        return k

    def join(self, a, b): self.p[self.find(a)] = self.find(b)


def merged(per_dialog):
    """{диалог: (значение, {(переменная, значение)})} -> [(значение, [диалоги])]: ветки одной награды (общая GLOBAL=значение) - один раз, берётся большая."""
    u, by = Union(), {}
    for k in sorted(per_dialog):
        u.find(k)
        for s in per_dialog[k][1]:
            if s in by: u.join(k, by[s])
            else: by[s] = k
    groups = collections.defaultdict(list)
    for k in sorted(per_dialog): groups[u.find(k)].append(k)
    return [(max(per_dialog[k][0] for k in g), g) for g in groups.values()]


class Econ:
    def __init__(self, d, party=6, cha=10, rep=10, merc=False):
        self.g = g = X.Game(d)
        self.party, self.cha, self.rep, self.merc = party, cha, rep, merc
        self.hof = B.XP_OFF > 0
        ext = X.open_db(d, "atlas_ext"); cre = X.open_db(d, "atlas_cre"); are = X.open_db(d, "atlas_are"); da = X.open_db(d, "atlas_2da")
        if not X.has(cre, "cre_item_orphan"):
            sys.exit("СТОП: atlas_cre.db старой версии (слоты предметов разобраны неверно): py repo\\scripts\\rebuild_all.py ... --only cre,edges,manifest")
        if "max_stack" not in [c[1] for c in ext.execute("pragma table_info(itm)")]:
            sys.exit("СТОП: atlas_ext.db старой версии (нет стопки и зачарования): py repo\\scripts\\rebuild_all.py ... --only ext,manifest")
        self._tables(da)
        self._items(ext)
        self._stores(ext)
        self._reach(cre)
        self.notes = collections.Counter()
        self._budget = None
        self.src = collections.defaultdict(list)        # RESREF -> [(область, вид, кто, ожидаемое число штук)]
        self.coins = collections.defaultdict(lambda: collections.defaultdict(float))   # область -> вид -> золото
        self.loot = collections.defaultdict(lambda: collections.defaultdict(float))    # область -> вид -> выручка за вещи
        self._typical_sale()
        rows = g.run(party)[0]
        self.level_in = {r["area"]: r["in"] for r in rows if r["area"]}
        self._foes(cre)
        self._containers(are)
        self._dialogs()
        self._scripts()

    # --- таблицы и предметы
    def _tables(self, da):
        def rows(res):
            out = {}
            for ri, rl, ci, v in da.execute("select row_idx, row_label, col_idx, val from da_cell where upper(res)=? order by row_idx, col_idx", (res,)):
                out.setdefault((ri, str(rl).upper()), []).append(str(v).upper())
            res_ = {}
            for (ri, rl), v in out.items(): res_.setdefault(rl, v)     # движок берёт первую строку с такой меткой
            return res_
        rt = "RT_FURY" if self.hof else "RT_NORM"
        self.rt_name, self.rt = rt, rows(rt)
        rep, chr_ = rows("REPMODST"), rows("CHRMODST")
        if not rep or not chr_: sys.exit("СТОП: в atlas_2da.db нет REPMODST или CHRMODST")
        self.rep_row = next(iter(rep.values())); self.chr_row = next(iter(chr_.values()))
        self.start_table = rows("STRTGOLD")

    def mod(self, row, value):
        """Значение таблицы по столбцу value (столбцы с 1); вне таблицы - крайний столбец."""
        return int(row[min(max(value, 1), len(row)) - 1])

    def _items(self, ext):
        self.items = {}
        for r, name, unid, t, price, flags, stack, lore, ench in ext.execute("select upper(resref), name, unid_name, item_type, price, flags, max_stack, lore, ench from itm"):
            self.items[r] = dict(name=name or unid or "", type=t, price=price, flags=flags, stack=stack, lore=lore, ench=ench, charges=[0, 0, 0], dmg="")
        for r, ab, ch, dn, ds, db_, at in ext.execute("select upper(resref), ab, charges, dice_n, dice_sides, dice_bonus, attack_type from itm_ability order by resref, ab"):
            it = self.items.get(r)
            if not it: continue
            if ab < 3: it["charges"][ab] = ch
            if not it["dmg"] and dn and ds and at in (1, 2, 4):   # ближний, дальний, метательный удар
                it["dmg"] = "%dd%d%s" % (dn, ds, "%+d" % db_ if db_ else "")

    def base(self, r, usage=(1, 0, 0)):
        it = self.items[r]
        if it["stack"] > 1: return it["price"] * max(usage[0], 1)
        total = left = 0
        for m, u in zip(it["charges"], usage):
            if m > 0: total += m; left += u
        if total: return it["price"] * left // total
        return it["price"]

    def full_usage(self, r, count=1):
        it = self.items[r]
        if it["stack"] > 1: return (max(count, 1), 0, 0)
        return tuple(it["charges"])

    def name(self, r):
        it = self.items.get(r)
        return it["name"] if it and it["name"] else ""

    # --- магазины
    def _stores(self, ext):
        self.stores = {}
        for r, t, name, flags, markup, sell, add in ext.execute("select upper(resref), type, name, flags, sell_markup, buy_markup, add_markdown from sto"):
            self.stores[r] = dict(type=t, name=name or "", flags=flags, markup=markup, sell=sell, add=add, buys=set(), sale=[])
        for r, t in ext.execute("select upper(store), item_type from sto_buys"):
            if r in self.stores: self.stores[r]["buys"].add(t)
        for r, item, c1, c2, c3, stock, inf in ext.execute("select upper(store), upper(item), charges1, charges2, charges3, stock, infinite from sto_sale order by store, seq"):
            if r in self.stores: self.stores[r]["sale"].append((item, (c1, c2, c3), stock, bool(inf & 1)))

    def _reach(self, cre):
        """Диалоги, до которых можно дойти в мире: говорящий расставлен в области или создаётся скриптом; дальше по переходам между диалогами.
        Диалоги существ, которых вызывает только заклинание, сюда не попадают."""
        g = self.g
        cre_dlg = {r: (dl or "").upper() for r, dl in cre.execute("select upper(resref), dialog from cre")}
        seeds = {d for d, a in g.dlg_areas.items() if a}
        for dst, in g.edges.execute("select dst from edge where role='spawns'"):
            seeds.add(cre_dlg.get(dst.split(":", 1)[1].upper(), ""))
        nxt = collections.defaultdict(set)
        for s, d in g.edges.execute("select src, dst from edge where role='goes_to'"):
            nxt[s.split(":", 1)[1].upper()].add(d.split(":", 1)[1].upper())
        seen, todo = set(), [s for s in seeds if s and s != "NONE"]
        while todo:
            x = todo.pop()
            if x in seen: continue
            seen.add(x); todo.extend(nxt.get(x, ()))
        self.reach = seen
        self.opens = collections.defaultdict(set)   # магазин -> диалоги
        for s, d in g.edges.execute("select src, dst from edge where role='opens_store'"):
            self.opens[d.split(":", 1)[1].upper()].add(s.split(":", 1)[1].upper())

    def buys_line(self, buys):
        """Типы предметов из списка магазина; длинный список - через исключения."""
        if not buys: return "ничего"
        have = {it["type"] for it in self.items.values() if it["price"] > 0}
        if len(buys & have) <= len(have) / 2: return ", ".join(type_name(t) for t in sorted(buys))
        rest = sorted(have - buys)
        return "почти всё, кроме: " + ", ".join(type_name(t) for t in rest) if rest else "все типы, у предметов которых есть цена"

    def where_store(self, r):
        """-> (часть игры, подпись «где»)."""
        areas, who = set(), []
        for d in sorted(self.opens.get(r, ())):
            a = self.g.dlg_areas.get(d, set())
            areas |= a
            label = self.g.dlg_who.get(d) or d
            if label not in who: who.append(label)
        if not self.opens.get(r): return "-", "ни один диалог не открывает"
        if not areas:
            return "-", "открывает %s (не привязан к области)" % ", ".join(sorted(self.opens[r])[:3])
        return part(min(areas)), "%s: %s" % ("/".join(sorted(areas)[:3]) + ("…" if len(areas) > 3 else ""), ", ".join(who[:3]))

    def world_stores(self):
        return sorted(r for r, s in self.stores.items() if s["type"] != 4)

    def goods(self, s):
        """Товары магазина: (RESREF, usage, вероятность, запас или None, ключ сокровищ или ""). Ключи раскрыты так же, как это делает движок."""
        out = []
        for item, usage, stock, inf in self.stores[s]["sale"]:
            key = item if item in self.rt else ""
            for r, p in expand(self.rt, item).items():
                if r in self.items:
                    out.append((r, (usage[0] or 1, usage[1], usage[2]) if key else usage, p, None if inf else stock, key))
        return out

    def price_at(self, store, r, usage, cha=None, merc=None):
        cha = self.cha if cha is None else cha
        merc = self.merc if merc is None else merc
        return buy_value(self.base(r, usage), self.stores[store]["markup"], self.mod(self.rep_row, self.rep), self.mod(self.chr_row, cha), merc)

    def _typical_sale(self):
        md = sorted(s["sell"] for r, s in self.stores.items() if s["type"] != 4 and s["flags"] & 2 and self.where_store(r)[0] != "-")
        self.typical_md = md[len(md) // 2] if md else 50
        self.accepted = set()
        for r, s in self.stores.items():
            if s["type"] != 4 and s["flags"] & 2 and self.where_store(r)[0] != "-": self.accepted |= s["buys"]

    def sale(self, r, usage, budget=True):
        """Выручка за предмет по обычному выкупу. Бит 0x800 - не продаётся (CStore::IsItemAcceptable); квестовые (бит 1) продать можно, но в бюджет они не идут."""
        it = self.items.get(r)
        if not it or r == GOLD or it["flags"] & 0x800 or (budget and it["flags"] & 1) or it["type"] not in self.accepted or it["price"] <= 0: return 0
        return sell_value(self.base(r, usage), it["price"], self.typical_md, 0, 0, False, it["type"], self.merc)

    # --- добыча
    def _take(self, area, kind, who, res, usage, count, movable_only):
        """Учесть предмет слота или контейнера: раскрыть ключ сокровищ, монеты - в золото, остальное - в выручку."""
        for r, p in expand(self.rt, res).items():
            it = self.items.get(r)
            if not it:
                if r not in ("", "NO_DROP"): self.notes["нет ITM: " + r] += 1
                continue
            if movable_only and not it["flags"] & 4: continue
            if r == GOLD:
                self.coins[area][kind] += gold_amount(usage[0], usage[1])[1] * p * count
                continue
            qty = max(usage[0], 1) if it["stack"] > 1 else 1
            self.src[r].append((area, kind, who, p * count * qty))
            self.loot[area][kind] += self.sale(r, usage) * p * count

    def _foes(self, cre):
        g = self.g
        gold = {r: v or 0 for r, v in cre.execute("select upper(resref), gold from cre")}
        items = collections.defaultdict(list)
        for r, item, c1, c2, c3 in cre.execute("select upper(resref), upper(item), c1, c2, c3 from cre_item order by resref, slot"):
            items[r].append((item, (c1 or 0, c2 or 0, c3 or 0)))
        loose = collections.defaultdict(list)       # записи без слота: в игре этих вещей нет
        for r, item in cre.execute("select upper(resref), upper(item) from cre_item_orphan order by resref, item"):
            loose[r].append(item)
        self.unslotted, self.n_unslotted = collections.defaultdict(set), 0
        for area in sorted(g.areas):
            for c, k in sorted(collections.Counter(g.placed(area, self.level_in.get(area, 1))).items()):
                self.coins[area]["foe"] += gold.get(c, 0) % 65536 * k        # движок кладёт золото словом (WORD)
                who = g.names.get(c) or c
                for item, usage in items.get(c, []):
                    self._take(area, "foe", "%s %s" % (c, who), item, usage, k, True)
                self.n_unslotted += len(loose.get(c, ())) * k
                worn = {i for i, u in items.get(c, [])}
                for item in loose.get(c, ()):
                    got = expand(self.rt, item)          # ключ с одним исходом - это сам предмет
                    if item not in worn: self.unslotted[next(iter(got)) if len(got) == 1 else item].add("%s %s" % (c, who))
        self.spawn_gold = sum(gold.get(c, 0) % 65536 for a, l in g.spawns.items() for c, r in l)

    def _containers(self, are):
        self.no_containers = not X.has(are, "are_item")
        self.dup_containers = 0
        if self.no_containers: return
        cont = collections.defaultdict(list)
        for a, ci, name, item, q1, q2, q3 in are.execute("select upper(i.area), i.cont_idx, c.name, upper(i.item), i.q1, i.q2, i.q3 from are_item i "
                                                        "left join are_container c on c.area=i.area and c.idx=i.cont_idx order by 1, 2, i.idx"):
            cont[(a, ci, name or "")].append((item, (q1 or 0, q2 or 0, q3 or 0)))
        sig = collections.Counter((k[2], tuple(v)) for k, v in cont.items())
        self.dup_containers = sum(n - 1 for n in sig.values() if n > 1)
        for (area, ci, name), lst in sorted(cont.items()):
            for item, usage in lst:
                self._take(area, "cont", "контейнер «%s»" % name if name else "контейнер %d" % ci, item, usage, 1, False)

    def _dialogs(self):
        g = self.g
        gold, goods, sinks, self.markups = {}, {}, {}, collections.defaultdict(set)
        self.far = []   # награды вне мира: (диалог, что, сколько)
        paid = {}       # (диалог, предмет) -> (цена, компоненты, метки заказа): покупка или заказ в диалоге
        orders = collections.defaultdict(set)   # (диалог, переменная, число) -> что забирают при заказе
        for res, st, act in g.dlg.execute("select upper(res), st, act from dlg_trans where act<>''"):
            sets = {(m.group(1).upper(), m.group(2)) for m in SG.finditer(act)}
            for m in CSM.finditer(act): self.markups[m.group(1).upper()].add((int(m.group(2)), int(m.group(3)), int(m.group(4)), res))
            for m in TG.finditer(act):
                e = sinks.setdefault(res, [0, set()]); e[0] = max(e[0], int(m.group(1))); e[1] |= sets
            taken = {m.group(1).upper() for m in TAKE.finditer(act)}
            cost = sum(int(m.group(1)) for m in TG.finditer(act))
            marks = [(m.group(1).upper(), int(m.group(2))) for m in INC.finditer(act)]
            for var, n in marks:
                if n > 0: orders[(res, var, n)] |= taken
            given = [(m.group(1).upper(), m.group(2), (int(m.group(3)), int(m.group(4)), int(m.group(5)))) for m in GIC.finditer(act)]
            given += [(m.group(1).upper(), m.group(2), (1, 0, 0)) for m in GI.finditer(act) if m.group(1).upper() != GOLD]   # сумма монет у говорящего неизвестна
            for item, target, usage in given:
                t = target.strip().strip('"').upper()
                if not (t.startswith("PROTAGONIST") or t.startswith("PLAYER") or t.startswith("LASTTALKEDTOBY")) or item in taken: continue
                if cost:
                    if item != GOLD:
                        old = paid.get((res, item))
                        if not old or cost < old[0]: paid[(res, item)] = (cost, set(taken), {(v, -n) for v, n in marks if n < 0})
                    continue
                if item == GOLD:
                    e = gold.setdefault((res, st), [0, set()])
                    e[0] = max(e[0], gold_amount(usage[0], usage[1])[1])
                    e[1] |= sets
                else:
                    k = (res, item)
                    e = goods.setdefault(k, [usage, set()])
                    if usage[0] > e[0][0]: e[0] = usage
        # золото: «от» - одна ветка на диалог, «до» - одна на состояние; ветки с общей GLOBAL=значение объединяются в обоих случаях
        inside = {k: v for k, v in gold.items() if k[0] in self.reach}
        per_dlg = {}
        for (res, st), (v, sets) in inside.items():
            e = per_dlg.setdefault(res, [0, set()]); e[0] = max(e[0], v); e[1] |= sets
        self.quest_gold, area_of = [], {}    # (сумма «от», диалоги, область)
        for v, keys in merged(per_dlg):
            area = g.primary({("dlg", k) for k in keys})
            self.quest_gold.append((v, keys, area))
            self.coins[area]["quest"] += v
            for k in keys: area_of[k] = area
        self.quest_more = collections.defaultdict(float)     # область -> сколько добавляет оценка «до»
        for v, keys in merged(inside): self.quest_more[area_of[keys[0][0]]] += v
        for v, keys, area in self.quest_gold: self.quest_more[area] -= v
        for res in sorted({k[0] for k in gold if k[0] not in self.reach}):
            self.far.append((res, GOLD, max(v for k, (v, x) in gold.items() if k[0] == res)))
        for (res, item), (usage, sets) in sorted(goods.items()):
            if res not in self.reach: self.far.append((res, item, max(usage[0], 1))); continue
            area = g.primary({("dlg", res)})
            who = "%s (диалог %s)" % (g.dlg_who.get(res, ""), res) if g.dlg_who.get(res) else "диалог " + res
            self._take(area, "quest", who, item, usage, 1, False)
        self.sinks = merged({r: (e[0], e[1]) for r, e in sinks.items() if r in self.reach})
        self.bought = collections.defaultdict(list)     # RESREF -> [(часть, диалог, цена, компоненты)]
        for (res, item), (cost, comps, marks) in sorted(paid.items()):
            for var, n in marks: comps |= orders.get((res, var, n), set())
            for r in expand(self.rt, item):
                if r in self.items:
                    a = g.primary({("dlg", res)})
                    self.bought[r].append((part(a), res, cost, tuple(sorted(comps))))

    def _scripts(self):
        """Что создают скрипты: вещи (условно, без счёта) и золото случайного ответа блока (арена и т. п.). В бюджет не входят."""
        self.made = collections.defaultdict(set)     # RESREF -> {скрипт}
        for res, s1 in self.g.bcs.execute("select distinct upper(res), upper(s1) from bcs_act where fn in ('CreateItem','CreateItemNumGlobal','CreatePartyItem','GiveItemCreate')"):
            for r in expand(self.rt, s1 or ""):
                if r in self.items and r != GOLD: self.made[r].add(res)
        blocks = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, []]))
        for res, blk, resp, weight, fn, s1, p1, p2 in self.g.bcs.execute(
                "select upper(res), blk, resp, weight, fn, s1, p1, p2 from bcs_act where (res, blk) in "
                "(select res, blk from bcs_act where upper(s1)=? and fn='GiveItemCreate') order by res, blk, resp, ord", (GOLD,)):
            e = blocks[(res, blk)][resp]; e[0] = weight
            if fn == "GiveItemCreate" and (s1 or "").upper() == GOLD: e[1].append(gold_amount(p1 or 0, p2 or 0))
        self.script_gold = []   # (скрипт, блок, доля, (min, mean, max))
        for (res, blk), resps in sorted(blocks.items()):
            total = sum(e[0] for e in resps.values()) or 1
            for e in resps.values():
                for a in e[1]: self.script_gold.append((res, blk, e[0] / total, a))

    # --- бюджет
    def start_gold(self, pick=None):
        """Деньги отряда на старте (STRTGOLD: кубики, бросков, прибавка, множитель); pick: среднее по классам, min или max."""
        per = []
        for row in self.start_table.values():
            try: sides, rolls, modifier, mult = (int(x) for x in row[:4])
            except (ValueError, TypeError): continue
            per.append(rolls * (modifier + (sides + 1) / 2.0) * mult)
        if not per: return 0
        return self.party * (pick(per) if pick else sum(per) / len(per))

    def parts(self):
        return sorted({part(a) for a in set(self.coins) | set(self.loot) if a})

    def budget(self):
        """[(часть, {вид: монеты}, выручка, монет накоплено, всего накоплено)]."""
        if self._budget is None: self._budget = self._make_budget()
        return self._budget

    def _make_budget(self):
        coins = collections.defaultdict(lambda: collections.defaultdict(float)); sale = collections.defaultdict(float)
        for a, kinds in self.coins.items():
            for k, v in kinds.items(): coins[part(a)][k] += v
        for a, v in self.quest_more.items(): coins[part(a)]["more"] += v
        for a, kinds in self.loot.items(): sale[part(a)] += sum(kinds.values())
        out, c, t = [], self.start_gold(), self.start_gold()
        for p in self.parts() + (["-"] if "-" in coins or "-" in sale else []):
            got = sum(v for k, v in coins[p].items() if k != "more")
            c += got; t += got + sale[p]
            out.append((p, coins[p], sale[p], c, t))
        return out

    def cum(self, p):
        """(монеты, всего) к концу части p; None, если части нет."""
        best = None
        for row in self.budget():
            if row[0] != "-" and p != "-" and row[0] <= p: best = (row[3], row[4])
        return best

    def share(self, price, p):
        c = self.cum(p)
        if not c: return "-"
        return " / ".join("<1%" if 0 < price * 100 < v else "%.0f%%" % (100.0 * price / v if v else 0) for v in c)

    # --- где достать предмет
    def sellers(self, r, outside=False):
        """[(часть, магазин, запас или None, usage, случайный ключ и его вероятность)]; без outside - только открываемые из области."""
        out = []
        for s in self.world_stores():
            if (self.where_store(s)[0] == "-") != outside: continue
            for i, usage, p, stock, key in self.goods(s):
                if i == r: out.append((self.where_store(s)[0], s, stock, usage, (key if p > 0.999 else "%s, шанс %.0f%%" % (key, 100 * p)) if key else ""))
        return sorted(out, key=lambda x: (x[0], x[1]))

    def first_part(self, r):
        parts = [x[0] for x in self.sellers(r)] + [part(a) for a, k, w, n in self.src.get(r, []) if a] + [x[0] for x in self.bought.get(r, []) if x[0] != "-"]
        return min(parts) if parts else None

    def peers(self, r_type, p, skip=""):
        """Предметы того же типа, которые к части p уже продаются или лежат."""
        out = []
        sold = collections.defaultdict(list)
        for s in self.world_stores():
            sp = self.where_store(s)[0]
            if sp == "-": continue
            for i, usage, prob, stock, key in self.goods(s):
                sold[i].append(sp)
        for r, it in self.items.items():
            if it["type"] != r_type or r == skip or it["price"] <= 0: continue
            ps = [x for x in sold.get(r, []) + [b[0] for b in self.bought.get(r, [])] if x != "-" and x <= p]
            fs = [part(a) for a, k, w, n in self.src.get(r, []) if a and part(a) <= p]
            if not ps and not fs: continue
            how = ", ".join(x for x in ("купить с " + min(ps) if ps else "", "найти с " + min(fs) if fs else "") if x)
            out.append((it["price"], it["ench"], r, it["name"], it["dmg"], how))
        return sorted(out, key=lambda x: (-x[1], -x[0], x[2]))


# --- вывод

def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join("" if c is None else str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def terms(e):
    return ("Условия цены: Харизма %d (%+d%% к наценке), репутация %d (%d%%), Mercantile %s. Меняются ключами --cha, --rep, --merc. "
            "Харизма и Mercantile - героя, открывшего лавку [I]; с «Учтивой магократией» добавьте ему 6."
            % (e.cha, e.mod(e.chr_row, e.cha), e.rep, e.mod(e.rep_row, e.rep), "есть" if e.merc else "нет"))


def rules(e):
    return "\n".join([
        "## Как считается [F код iwd2r T3; в игре сверены цены покупки у Освальда]",
        "- покупка: цена ITM x стопка или заряды x наценка магазина, поправленная на репутацию и Харизму; Mercantile снимает 5%. Берите Харизму героя, открывшего лавку: так сходится в игре; по реконструкции кода берётся последний по портретам, но перестановка портретов цену не изменила [?];",
        "- «Учтивая магократия» даёт открывшему лавку ещё +6 Харизмы: по описанию черты только у волшебников и колдунов, по коду мода у любого торговца [F IEex];",
        "- продажа от Харизмы и репутации не зависит: цена x процент выкупа (Mercantile героя, из чьей сумки продают, добавляет 5%); запас такого же товара в магазине снижает процент, но не ниже 20%; самоцветы, кольца, амулеты и тип 70 не дешевеют;",
        "- с убитых падают только предметы из слотов с битом Movable и золото; запись предмета в файле существа без слота движок не загружает; ключи случайных сокровищ берутся из %s, последняя запись строки не выпадает;" % e.rt_name,
        "- квестовые скидки `ChangeStoreMarkup` в одиночной игре по коду не применяются: цены берутся из файла магазина."])


def overview(e):
    print("# Экономика: золото, цены, магазины\n\nСложность: %s. Отряд %d.\n%s\n" % ("Heart of Fury (RT_FURY)" if e.hof else "обычная (RT_NORM)", e.party, terms(e)))
    print(rules(e))
    print("\n## Золото отряда по частям игры [I]\nСредние значения случайных сумм. «Монеты» - то, что достаётся деньгами; «выручка» - если продать всю добычу по выкупу %d%% (верхняя оценка: без падения цены, квестовые предметы не считаются). Порядок частей по номерам областей принят за порядок прохождения." % e.typical_md)
    rows = []
    for p, coins, sale, c, t in e.budget():
        q, more = coins.get("quest", 0), coins.get("more", 0)
        rows.append([p, num(coins.get("foe", 0)), "нет данных" if e.no_containers else num(coins.get("cont", 0)), num(q) if round(more) == 0 else "%s-%s" % (num(q), num(q + more)), num(c), num(sale), num(t)])
    print("\nНа старте: в среднем %s монет на отряд, от %s до %s в зависимости от классов (STRTGOLD)." % (num(e.start_gold()), num(e.start_gold(min)), num(e.start_gold(max))))
    print("«За диалоги» - диапазон: меньше - одна награда на диалог, больше - по одной на каждое состояние диалога; накопленное считается по меньшей.")
    print(table(["часть", "монеты с врагов", "из контейнеров", "за диалоги", "монет накоплено", "выручка за добычу", "всего накоплено"], rows))
    top = max((t for p, c_, s, c, t in e.budget()), default=0) or 1
    print()
    for p, coins, sale, c, t in e.budget():
        if p != "-": print("    %-8s %s %s" % (p, X.bar(t, top), num(t)))
    print("Строка «-» - награды диалогов без области (например, реплики спутников).")
    money = collections.defaultdict(lambda: [0.0, 0.0, set()])     # RESREF -> [штук, выручка, части]
    for r, l in e.src.items():
        value = e.sale(r, e.full_usage(r))
        for a, kind, who, n in l:
            m = money[r]; m[0] += n; m[1] += value * n; m[2].add(part(a))
    top_items = sorted(money.items(), key=lambda x: (-x[1][1], x[0]))[:8]
    if top_items:
        print("\nОткуда выручка: самые дорогие виды добычи (полный экземпляр, %d%% цены)." % e.typical_md)
        print(table(["предмет", "название", "штук", "выручка", "части"], [[r, e.name(r), fmt_qty(n), num(v), ", ".join(sorted(p_))] for r, (n, v, p_) in top_items]))

    print("\n## Магазины по частям [F файлы STO; место по диалогу, который открывает магазин]")
    rows, outside = [], []
    for s in e.world_stores():
        st = e.stores[s]
        p, where = e.where_store(s)
        if p == "-": outside.append(s); continue
        goods = [(e.price_at(s, i, u), i) for i, u, prob, n, key in e.goods(s) if prob > 0.999]
        dear = max(goods) if goods else None
        rows.append((p, [p, s, st["name"] or STORE_KIND.get(st["type"], ""), STORE_KIND.get(st["type"], st["type"]), where, "%d%%" % st["markup"], "%d%%" % st["sell"] if st["flags"] & 2 else "не покупает",
                                   len(st["sale"]), "%s %s: %s (%s)" % (dear[1], e.name(dear[1]), num(dear[0]), e.share(dear[0], p)) if dear else "-"]))
    print("Доля золота: цена к накопленному к концу этой части (только монеты / с продажей добычи).")
    print(table(["часть", "магазин", "название", "вид", "где", "наценка", "выкуп", "позиций", "самый дорогой товар"], [r for a, r in sorted(rows)]))
    if outside: print("\nНе открываются из области (%d): %s." % (len(outside), ", ".join(outside)))

    print("\n## Зачарование +2 и выше, дёшево и рано [I]\nПродаётся в первых двух частях и стоит не больше 10% всего золота, накопленного к концу этой части.")
    cheap = {}
    for s in e.world_stores():
        p = e.where_store(s)[0]
        if p not in ("AR1xxx", "AR2xxx") or not e.cum(p): continue
        for i, u, prob, n, key in e.goods(s):
            it = e.items[i]
            if prob <= 0.999 or it["ench"] < 2: continue
            price = e.price_at(s, i, u)
            if price <= 0.1 * e.cum(p)[1] and (i not in cheap or price < cheap[i][3]): cheap[i] = (p, i, s, price, it)
    if not cheap: print("- нет")
    else:
        print(table(["предмет", "название", "тип", "зачарование", "урон", "цена", "магазин", "часть"],
                    [[i, it["name"], type_name(it["type"]), "+%d" % it["ench"], it["dmg"], num(price), s, p]
                     for p, i, s, price, it in sorted(cheap.values(), key=lambda x: (x[0], -x[4]["ench"], x[3], x[1]))]))

    print("\n## Не входит в сумму")
    if e.no_containers: print("- [?] контейнеры: в atlas_are.db нет таблицы are_item (rebuild_all.py --only are,manifest)")
    elif e.dup_containers: print("- [I] контейнеров с тем же именем и содержимым, что у другого: %d. Это могут быть версии одной локации, тогда они посчитаны дважды" % e.dup_containers)
    if e.spawn_gold: print("- золото врагов из CreateCreature (условно): до %s" % num(e.spawn_gold))
    if e.n_unslotted: print("- записи предметов без слота в файлах расставленных врагов: %s. Движок их не загружает, в добычу они не входят [F код]" % num(e.n_unslotted))
    if e.g.cameos: print("- " + X.cameo_note(e.g.cameos))
    print("- вещи и деньги существ, которых создают скрипты: их появление условно")
    if e.script_gold:
        by = collections.defaultdict(list)
        for res, blk, p, a in e.script_gold: by[res].append((p, a))
        for res, l in sorted(by.items()):
            print("- повторяемые награды скрипта %s: %d вариантов, за раз от %s до %s с шансом %.0f-%.0f%% [F]" % (res, len(l), num(min(a[0] for p, a in l)), num(max(a[2] for p, a in l)), 100 * min(p for p, a in l), 100 * max(p for p, a in l)))
    far = [(r, i, v) for r, i, v in e.far if i == GOLD]
    if far: print("- золото в диалогах, до которых из мира не дойти (вызов заклинанием, брошенные диалоги): %s" % ", ".join("%s %s" % (r, num(v)) for r, i, v in far))
    paid = sum(v for v, k in e.sinks)
    print("- расходы не вычитаются: выплаты в диалогах по выбору игрока - до %s (включая заказы и покупки в диалогах, предметов: %d); покупки в лавках, ночлег, храмы" % (num(paid), len(e.bought)))
    print("- не моделируется: карманные кражи, кражи из магазинов, цена опознания, повторяющиеся встречи при отдыхе и точки появления")
    print("\nПодробности: econ <ПРЕДМЕТ>, econ <МАГАЗИН>, econ <ПРЕДМЕТ> --in <МАГАЗИН> [--price N].")


def item_card(e, r):
    it = e.items[r]
    flags = [n for bit, n in ((4, "падает с убитых (Movable)"), (1, "квестовый (critical)")) if it["flags"] & bit]
    if not it["flags"] & 4: flags.append("с убитых не падает")
    ch = [m for m in it["charges"] if m > 0] if it["stack"] <= 1 else []
    print("# %s %s: цена и доступность\n" % (r, it["name"]))
    print("Тип: %s. Цена в ITM: %s. Стопка: %d. Зачарование: %d. Заряды: %s. Урон: %s. Опознание: %s. %s [F ITM]"
          % (type_name(it["type"]), num(it["price"]), it["stack"], it["ench"], "/".join(map(str, ch)) or "нет", it["dmg"] or "-", "нужно (%d)" % it["lore"] if it["lore"] else "не нужно", ", ".join(flags).capitalize()))
    print("\n%s\n" % terms(e))


def show_item(e, r):
    item_card(e, r)
    sellers = e.sellers(r)
    print("## Где купить")
    if not sellers: print("- ни в одном магазине" + (" (но можно в диалоге, ниже)" if e.bought.get(r) else ""))
    else:
        rows = []
        for p, s, stock, usage, key in sellers:
            price = e.price_at(s, r, usage)
            rows.append([p, s, e.stores[s]["name"], e.where_store(s)[1], "∞" if stock is None else stock, num(price), num(e.price_at(s, r, usage, cha=20, merc=True)), e.share(price, p), key])
        print(table(["часть", "магазин", "название", "где", "запас", "цена", "цена при Харизме 20 и Mercantile", "доля золота (монеты / всё)", "записан ключом"], rows))
    hidden = [x[1] for x in e.sellers(r, outside=True)]
    if hidden: print("Ещё в магазинах, которые из области не открываются (%d): %s." % (len(hidden), ", ".join(hidden)))
    if e.bought.get(r):
        rows = [[p, d, e.g.dlg_who.get(d) or "", num(c), ", ".join(("%s %s" % (i, e.name(i))).strip() for i in x), e.share(c, p)] for p, d, c, x in e.bought[r]]
        print("\n## Купить или заказать в диалоге [F DLG; цена в тексте действия, от Харизмы не зависит]")
        print(table(["часть", "диалог", "кто", "цена", "ещё нужно принести", "доля золота (монеты / всё)"], rows))
    print("\n## Где найти бесплатно [F расстановка и содержимое; ожидаемое число штук]")
    src = collections.defaultdict(float)
    for a, kind, who, n in e.src.get(r, []): src[(part(a), a or "-", kind, who)] += n
    if not src: print("- не найдено ни у расставленных врагов, ни в контейнерах, ни в наградах")
    else:
        by_part = collections.defaultdict(float)
        for (p, a, kind, who), n in src.items(): by_part[p] += n
        print("Всего по частям: %s." % ", ".join("%s - %s" % (p, fmt_qty(n)) for p, n in sorted(by_part.items())))
        rows = [[p, a, KIND[kind], who, fmt_qty(n)] for (p, a, kind, who), n in sorted(src.items())]
        print(table(["часть", "область", "как", "кто или где", "штук"], rows[:40]))
        if len(rows) > 40: print("... ещё строк: %d" % (len(rows) - 40))
    if e.no_containers: print("- [?] контейнеры не проверены: нет are_item")
    if e.made.get(r): print("- создают скрипты (условно, в счёт не входит): %s" % fmt_list(sorted(e.made[r]), 8))
    far = sorted({x[0] for x in e.far if x[1] == r})
    if far: print("- дают в диалогах, до которых из мира не дойти: %s" % ", ".join(far))
    if e.unslotted.get(r): print("- записан без слота (в игре у существа его нет, не выпадет): %s [F код]" % fmt_list(sorted(e.unslotted[r]), 8))
    print("- не искали [?]: выдачу из Lua IEex, карманные кражи, случайные встречи при отдыхе")
    it = e.items[r]
    got = e.sale(r, e.full_usage(r), budget=False)
    print("\n## Продажа [F код]")
    if not got: print("- не купит ни один магазин (без цены, тип не принимают или бит «не продаётся»)")
    else:
        print("- при выкупе %d%% за полный экземпляр дадут %s (неопознанный - 1)%s" % (e.typical_md, num(got), "; тип не дешевеет от запаса" if it["type"] in JEWEL else "; каждая такая штука в запасе снижает процент, но не ниже 20%"))
        endless = [x[1] for x in sellers if x[2] is None]
        if endless and it["type"] not in JEWEL:
            print("- там, где он в бесконечном запасе (%s), - только %s" % (", ".join(endless), num(sell_value(e.base(r, e.full_usage(r)), it["price"], e.typical_md, 0, 0, True, it["type"], e.merc))))
        if it["flags"] & 1: print("- квестовый: код разрешает продать, но квест может сломаться [I]")
    peers_table(e, e.items[r]["type"], e.first_part(r), r)


def fmt_list(xs, top): return ", ".join(xs[:top]) + (" и ещё %d" % (len(xs) - top) if len(xs) > top else "")


def fmt_qty(n): return "%.2f" % n if n < 10 and abs(n - round(n)) > 0.005 else num(n)


def peers_table(e, itype, p, skip):
    if not p or p == "-":
        print("\n## Для сравнения\nПредмет нигде в мире не достать: сравнивать не с чем по частям.")
        return
    peers = e.peers(itype, p, skip)
    print("\n## Для сравнения: %s, доступные к части %s [I]" % (type_name(itype), p))
    if not peers: print("- других нет")
    else:
        print(table(["предмет", "название", "цена ITM", "зачарование", "урон", "откуда"],
                    [[r, n, num(pr), "+%d" % en if en else "", d, how] for pr, en, r, n, d, how in peers[:15]]))
        if len(peers) > 15: print("... ещё: %d (сортировка: зачарование, потом цена)" % (len(peers) - 15))
    print("\nСила эффектов предмета не оценивается: сравнивайте эффекты командой `get <RESREF>`.")


def show_store(e, s):
    st = e.stores[s]
    p, where = e.where_store(s)
    print("# %s %s: магазин\n" % (s, st["name"]))
    print("Вид: %s. Часть: %s. Где: %s. Наценка %d%%, выкуп %d%%, падение выкупа за штуку в запасе %d%%. %s%s [F STO]"
          % (STORE_KIND.get(st["type"], st["type"]), p, where, st["markup"], st["sell"], st["add"],
             "Игрок может покупать. " if st["flags"] & 1 else "Купить нельзя. ", "Игрок может продавать." if st["flags"] & 2 else "Продать нельзя."))
    print("Покупает: %s." % e.buys_line(st["buys"]))
    for markup, sell, add, dlg in sorted(e.markups.get(s, [])):
        print("- диалог %s меняет наценку на %d%% / выкуп %d%% / падение %d%%: по коду в одиночной игре не применяется [F код, в игре не проверено]" % (dlg, markup, sell, add))
    print("\n%s\n" % terms(e))
    rows, missing = [], []
    for item, usage, stock, inf in st["sale"]:
        got = [(r, q) for r, q in sorted(expand(e.rt, item).items(), key=lambda x: (-x[1], x[0])) if r in e.items]
        if len(got) == 1 and got[0][1] > 0.999:
            r, key = got[0][0], item if item in e.rt else ""
            use = (usage[0] or 1, usage[1], usage[2]) if key else usage
            price = e.price_at(s, r, use)
            rows.append((price, [r, e.name(r), "∞" if inf else stock, num(price), num(e.price_at(s, r, use, cha=20, merc=True)), e.share(price, p), key]))
        else:
            names = ", ".join("%s %.0f%%" % (r, 100 * q) for r, q in got[:6]) + ("… ещё %d" % (len(got) - 6) if len(got) > 6 else "")
            missing.append([item, "∞" if inf else stock, names or "ничего (такого предмета нет)"])
    print("## Товары (строк: %d)" % len(st["sale"]))
    print(table(["предмет", "название", "запас", "цена", "цена при Харизме 20 и Mercantile", "доля золота (монеты / всё)", "записан ключом"], [r for pr, r in sorted(rows, key=lambda x: (-x[0], x[1][0]))]))
    if rows and any(r[6] for pr, r in rows): print("Ключ - строка %s: движок подставляет предмет по сложности." % e.rt_name)
    if missing:
        print("\n## Случайные товары и ключи без предмета [F %s]" % e.rt_name)
        print(table(["ключ", "запас", "что может оказаться"], missing))


def show_change(e, r, s, price=None, itype=None):
    """Что изменится, если предмет r (или новый) появится в магазине s."""
    if s not in e.stores: sys.exit("СТОП: магазина %s нет" % s)
    if r in e.items:
        item_card(e, r)
        it = e.items[r]
    else:
        if price is None or itype is None: sys.exit("СТОП: предмета %s нет в игре; для нового задайте --price N и --type T (тип ITM)" % r)
        it = dict(name="новый предмет", type=itype, price=price, stack=1, ench=0, charges=[0, 0, 0], lore=0, flags=4, dmg="")
        e.items[r] = it
        print("# %s: новый предмет, тип %s\n\n%s\n" % (r, type_name(itype), terms(e)))
    if price is not None: it["price"] = price
    if itype is not None: it["type"] = itype
    st = e.stores[s]
    p, where = e.where_store(s)
    usage = e.full_usage(r)
    cost = e.price_at(s, r, usage)
    if price is not None: print("Цена ITM одна на всю игру: значение %s действует во всех магазинах и при продаже." % num(price))
    print("## В магазине %s %s (%s; %s)" % (s, st["name"], p, where))
    print("- цена в ITM %s: игрок платит %s, при Харизме 20 и Mercantile %s [F код]" % (num(it["price"]), num(cost), num(e.price_at(s, r, usage, cha=20, merc=True))))
    markup = st["markup"] * (e.mod(e.rep_row, e.rep) + e.mod(e.chr_row, e.cha)) // 100 - (5 if e.merc else 0)
    if price is not None and markup > 0 and it["price"] > 0:
        units = e.base(r, usage) / it["price"] or 1
        print("- если %s - это то, что должен платить игрок, в ITM нужна цена %s" % (num(price), num(math.ceil(price * 100 / (markup * units)))))
    if e.cum(p):
        print("- это %s золота отряда к концу части %s (только монеты / с продажей добычи) [I]" % (e.share(cost, p), p))
    else:
        print("- часть игры для этого магазина неизвестна, долю золота посчитать не из чего [?]")
    here = [x for x in e.sellers(r) + e.sellers(r, outside=True) if x[1] == s]
    if here: print("- этот магазин уже продаёт его: %s" % num(e.price_at(s, r, here[0][3])))
    before = [x for x in e.sellers(r) if x[1] != s]
    found = sorted({part(a) for a, k, w, n in e.src.get(r, []) if a})
    if before: print("- уже продаётся: %s" % ", ".join("%s (%s, %s)" % (x[1], x[0], num(e.price_at(x[1], r, x[3]))) for x in before))
    if found: print("- уже можно найти: части %s" % ", ".join(found))
    for p_, d, c, x in e.bought.get(r, []): print("- уже можно получить в диалоге %s (%s) за %s%s" % (d, p_, num(c), " и " + ", ".join("%s %s" % (i, e.name(i)) for i in x) if x else ""))
    if e.made.get(r): print("- создают скрипты: %s" % fmt_list(sorted(e.made[r]), 8))
    if not before and not found and not e.bought.get(r) and not e.made.get(r):
        print("- в магазинах, у врагов, в контейнерах и наградах его нет: изменение добавит его впервые [I]")
    peers_table(e, it["type"], p, r)


def show(d, key="", store="", price=None, itype=None, cha=10, rep=10, merc=False, party=6):
    if not 1 <= party <= 6: sys.exit("СТОП: --party от 1 до 6")
    e = Econ(d, party, cha, rep, merc)
    R = key.upper()
    if R in e.rt:
        got = expand(e.rt, R)
        if len(got) == 1 and next(iter(got)) in e.items:
            print("%s - ключ %s: на этой сложности это %s.\n" % (R, e.rt_name, next(iter(got))))
            R = next(iter(got))
    if store: return show_change(e, R or "NEW", store.upper(), price, itype)
    if not R: return overview(e)
    if R in e.stores: return show_store(e, R)
    if R in e.items:
        if price is not None:
            print("Расчёт с ценой ITM %s вместо %s: в игре цена другая.\n" % (num(price), num(e.items[R]["price"])))
            e.items[R]["price"] = price
        return show_item(e, R)
    sys.exit("СТОП: %s не найден ни среди предметов, ни среди магазинов (поиск по названию: search <текст>)" % R)
