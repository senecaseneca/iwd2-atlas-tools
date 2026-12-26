#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Замена рабочих баз собранными: либо все, либо ни одной. Используется rebuild_all.py."""
import os, shutil


def publish(stage, target, names, backups, stamp):
    """Переносит names из stage в target. При любой ошибке возвращает прежние файлы и пробрасывает ошибку."""
    for n in names:
        if not os.path.isfile(os.path.join(stage, n)): raise FileNotFoundError("не создан " + n)
    moved, placed = [], []
    try:
        for n in names:  # сначала убираем все старые: открытая в другой программе база (Windows) даст ошибку здесь
            old = os.path.join(target, n)
            if os.path.isfile(old): os.replace(old, old + ".prev"); moved.append(old)
        for n in names:
            new = os.path.join(target, n)
            os.replace(os.path.join(stage, n), new); placed.append(new)
    except BaseException:
        for p in placed: os.remove(p)
        for old in moved: os.replace(old + ".prev", old)
        raise
    if moved: os.makedirs(backups, exist_ok=True)
    for old in moved: shutil.move(old + ".prev", os.path.join(backups, "%s.%s.bak" % (os.path.basename(old), stamp)))
