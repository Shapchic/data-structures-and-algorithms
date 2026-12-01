#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ДЗ 1. Исправленная версия алгоритма быстрой сортировки (quicksort).

Исправлены оба дефекта, выявленные при верификации dz01-ai-code.py:
1. Дефект корректности: строгие неравенства (< и >) отбрасывали дубликаты,
   равные опорному элементу. Добавлен трёхпутевой раздел (smaller / equal / larger).
2. Дефект производительности: выбор первого элемента pivot = data[0] вызывал
   деградацию до O(n^2) и RecursionError на отсортированных и обратно
   отсортированных массивах. Применён случайный выбор опорного элемента
   (ожидаемая сложность O(n log n) на любых входах).
"""
from __future__ import annotations

import random


def quicksort_fixed(data: list[int], rng: random.Random | None = None) -> list[int]:
    """Исправленная быстрая сортировка с трёхпутевым разбиением и случайным pivot.

    Не модифицирует исходный список; возвращает новый отсортированный список.
    Ожидаемая временная сложность: O(n log n) на любых классах входов.
    """
    if len(data) <= 1:
        return list(data)

    if rng is None:
        rng = random.Random(42)

    def _sort(arr: list[int]) -> list[int]:
        if len(arr) <= 1:
            return arr
        pivot = arr[rng.randrange(len(arr))]
        smaller = [x for x in arr if x < pivot]
        equal = [x for x in arr if x == pivot]
        larger = [x for x in arr if x > pivot]
        return _sort(smaller) + equal + _sort(larger)

    return _sort(list(data))


if __name__ == "__main__":
    example = [5, 2, 9, 1, 7, 5, 2]
    print("Input :", example)
    print("Sorted:", quicksort_fixed(example))
