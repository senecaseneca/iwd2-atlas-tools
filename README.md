# iwd2-atlas-tools

Read-only инструменты и WeiDU-моды (`US_*`) для построения «цифровой модели» Icewind Dale 2 Enhanced Edition (ReBuild by Foxx, IWD2EE 3.4.2): структурированной базы для модмейкеров, из которой по теме («лес», «лечебные зелья», «квест X») можно получить полный контекст: области, существа, предметы, NPC, переменные, триггеры, связи и правила движка.

**Данные игры в репозиторий не входят** (только код, схема и документация). Базы `atlas.db` / `atlas_links.db` строятся локально из вашей собственной установки игры скриптами из `scripts/`.

Проект личный, некоммерческий, фанатский. IWD2, IWD2:EE и ReBuild принадлежат их правообладателям и авторам.

## Три слоя
1. **Данные** — `atlas.db`: области, существа, предметы, диалоги, спеллы, магазины, граф.
2. **Связи** — `atlas_links.db`: ссылки скриптов, переменных, диалогов, RT-таблиц, слоёв ресурсов, IEex.
3. **Правила движка** — [`docs/engine_semantics_registry.md`](docs/engine_semantics_registry.md).

Цель и приёмка — [`docs/goal_digital_model_product_2026-12-16.md`](docs/goal_digital_model_product_2026-12-16.md).

## Метки достоверности
`[F]` факт из файла · `[V]` проверено в игре · `[I]` вывод · `[H]` гипотеза · `[?]` неизвестно. Уровни доверия T1–T5 — в `docs/status_findings_trust_levels_2026-12-14.md`.

## Структура
- `docs/` — цель, реестр правил движка, план аудита, уровни доверия, методология, архитектура; `docs/ref/` — справочники (2DA, диалоги, триггеры/действия, EE); `docs/migration/` — инструкции и стартовый набор для нового проекта Claude
- `schema/` — `us_schema.txt`: схемы `atlas.db` и `atlas_links.db` (только имена таблиц и колонок)
- `scripts/` — парсеры (`01…`, `50…`) и read-only проверки (`us_*.py`)
- `mods/` — WeiDU-компоненты `US_*` (TP2/D/BAF/TRA)

## Запуск (Windows, `py`)
```
py scripts\us_binref.py "C:\Games\Icewind Dale 2 (ReBuild)" out.txt NAME1 NAME2
py scripts\us_schema.py out.txt
```
Все `us_*` скрипты читают данные и ничего не изменяют в игре. Изменения игры — только через обратимые компоненты `US_*` WeiDU с резервной копией.

## Связи и пробелы (atlas_edges.db)
`rebuild_all.py --only are,edges,manifest` строит единую таблицу связей из готовых баз.
`ctx.py --dir <папка> edges <RESREF>` -- связи с доказательностью; `ctx.py --dir <папка> gaps <RESREF> ...` -- что по теме не проверено или не найдено.

## Движок (atlas_engine.db)
Нужны клоны `thierbig/iwd2r` и `Gibberlings3/iesdp` (читаются на месте, код движка в базу не копируется).

    py repo\scripts\us_engine.py --dir <папка> --iwd2r <клон iwd2r> --iesdp <клон iesdp>
    py repo\scripts\ctx.py --dir <папка> engine UseItem          (или trigger:0x400F, opcode:98)

Обработчики относятся к восстановленному ванильному движку; патчи IEex берутся из `docs/ieex/site-triage.tsv` iwd2r.

## Экземпляры ресурсов (atlas_inv.db)
`rebuild_all.py --only inv,manifest` хеширует копии в BIF и в `override`; `ctx.py --dir <папка> versions <RESREF>` показывает обе.

## Поиск по эффекту
    py repo\scripts\ctx.py --dir <папка> effect 17 98 MEHEALIN      (номера опкодов и функции Lua опкода 500)

## Сравнение диалогов
    py repo\scripts\us_dlg_diff.py <старый.dlg> <новый.dlg> --game "<папка игры>" --out diff.txt

## Проверка после мода
    py repo\scripts\ctx.py --dir <папка> check --save   # до установки мода
    (установить мод, пересобрать базы rebuild_all.py)
    py repo\scripts\ctx.py --dir <папка> --out check.txt check
Показывает только новое: ссылки на отсутствующие ресурсы, переменные без писателя, ошибки разбора,
пропавшие связи из `scripts/link_tests.tsv`, компоненты WeiDU и изменённые ресурсы (нужна atlas_inv.db).

## Справочник эффектов, триггеров, действий (atlas_ref.db)
`rebuild_all.py --only ref,manifest`; `ctx.py --dir <папка> ref [op:98 | 0x407F | имя]`. Отчёты `get`, `effect`, `script`, `refs`, `boss`, `pack heal` берут из него названия и пометки «не работает» / «скрытое».

- Что работает: `scripts/engine_facts.tsv`, факты из кода движка (`thierbig/iwd2r`) и список того, что добавляет IEex. Пересобрать: `py scripts\us_engine_facts.py --iwd2r <клон iwd2r>`.
- Названия и описания: ваша копия IESDP в `<папка>\iesdp`. Права на IESDP защищены, поэтому его текста в репозитории нет.
