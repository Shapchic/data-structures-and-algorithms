#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ДЗ 1. Верификация ИИ-сгенерированной сортировки.

Скрипт выполняет полную 4-шаговую верификацию исходного ИИ-кода (dz01-ai-code.py):
1. Проверка инвариантов (упорядоченность и сохранение мультимножества);
2. Прогон по репрезентативным классам входов;
3. Сверка с эталоном sorted() на 300 случайных входах с поиском мин. контрпримера;
4. Профилирование на random / sorted / reversed входах до проявления деградации/RecursionError.

Также выполняется повторная верификация исправленной версии (dz01-quicksort-fixed.py)
и строятся сравнительные графики.

Запуск:
    python dz01-verification-starter.py --variant 21
    python dz01-verification-starter.py --variant 21 --out ../../reports/images
"""
from __future__ import annotations

import argparse
from collections import Counter
import importlib.util
from pathlib import Path
import random
import statistics
import sys
import time

try:
    import matplotlib.pyplot as plt
    MATPLOTLIB_AVAILABLE = True
except ImportError:
    MATPLOTLIB_AVAILABLE = False

# ---------------------------------------------------------------------------
# 0. Загрузка проверяемого и исправленного кода
# ---------------------------------------------------------------------------

AI_CODE_PATH = Path(__file__).with_name("dz01-ai-code.py")
FIXED_CODE_PATH = Path(__file__).with_name("dz01-quicksort-fixed.py")


def _load_symbol(path: Path, module_name: str, symbol: str):
    """Загружает функцию symbol из файла path по абсолютному пути."""
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return getattr(module, symbol)


quicksort = _load_symbol(AI_CODE_PATH, "dz01_ai_code", "quicksort")
quicksort_fixed = (
    _load_symbol(FIXED_CODE_PATH, "dz01_quicksort_fixed", "quicksort_fixed")
    if FIXED_CODE_PATH.is_file()
    else None
)

# ---------------------------------------------------------------------------
# 1. Шаг 1 методики: инварианты сортировки
# ---------------------------------------------------------------------------


def is_sorted(a: list[int]) -> bool:
    """Инвариант 1: последовательность упорядочена по неубыванию."""
    return all(a[i] <= a[i + 1] for i in range(len(a) - 1))


def same_multiset(a: list[int], b: list[int]) -> bool:
    """Инвариант 2: b — перестановка a (мультимножества элементов совпадают)."""
    return Counter(a) == Counter(b)


def check_invariants(original: list[int], result: list[int]) -> list[str]:
    """Возвращает список нарушенных инвариантов (пустой список — нарушений нет)."""
    violations: list[str] = []
    if not is_sorted(result):
        violations.append("нарушена упорядоченность (элементы не по неубыванию)")
    if not same_multiset(original, result):
        violations.append(
            f"нарушено мультимножество: длина {len(original)} -> {len(result)}, "
            f"потеряны элементы {list((Counter(original) - Counter(result)).elements())}"
        )
    return violations


# ---------------------------------------------------------------------------
# 2. Шаг 2 методики: репрезентативные тесты
# ---------------------------------------------------------------------------


def representative_cases(rng: random.Random) -> list[tuple[str, list[int]]]:
    """Именованные тестовые входы по классам методики."""
    return [
        ("граничный: пустой", []),
        ("граничный: один элемент", [42]),
        ("граничный: два элемента (неупоряд.)", [7, -3]),
        ("граничный: два равных элемента", [5, 5]),
        ("вырожденный: все элементы равны", [9, 9, 9, 9, 9]),
        ("вырожденный: уже отсортированный", list(range(-5, 10))),
        ("вырожденный: обратно отсортированный", list(range(10, -5, -1))),
        (
            "типовой: случайный с дубликатами и отрицательными",
            [rng.randint(-15, 15) for _ in range(25)],
        ),
    ]


def run_representative_tests(rng: random.Random, sort_fn=quicksort, label: str = "quicksort (ИИ)") -> int:
    """Прогоняет sort_fn по всем классам входов и печатает нарушения инвариантов."""
    print(f"\n--- Шаги 1–2: репрезентативные тесты [{label}] ---")
    failures = 0
    for case_name, data in representative_cases(rng):
        res = sort_fn(data)
        violations = check_invariants(data, res)
        status = "OK" if not violations else "FAIL: " + "; ".join(violations)
        if violations:
            failures += 1
        print(f"  [{case_name:<48}] -> {status}")
    return failures


# ---------------------------------------------------------------------------
# 3. Шаг 3 методики: сравнение с эталоном sorted()
# ---------------------------------------------------------------------------


def compare_with_reference(
    rng: random.Random, runs: int = 300, sort_fn=quicksort, label: str = "quicksort (ИИ)"
) -> tuple[int, list[int] | None]:
    """Сверка sort_fn с sorted() на сотнях случайных входов."""
    mismatches = 0
    min_counterexample: list[int] | None = None

    for _ in range(runs):
        size = rng.randint(0, 30)
        data = [rng.randint(-10, 10) for _ in range(size)]
        actual = sort_fn(data)
        expected = sorted(data)
        if actual != expected:
            mismatches += 1
            if min_counterexample is None or len(data) < len(min_counterexample):
                min_counterexample = list(data)

    print(f"\n--- Шаг 3: сверка с sorted() [{label}] на {runs} входах ---")
    print(f"  Расхождений: {mismatches} из {runs}")
    if min_counterexample is not None:
        print(
            f"  Минимальный контрпример: вход={min_counterexample}, "
            f"получено={sort_fn(min_counterexample)}, "
            f"ожидалось={sorted(min_counterexample)}"
        )
    return mismatches, min_counterexample


# ---------------------------------------------------------------------------
# 4. Шаг 4 методики: бенчмарк на трёх классах входов
# ---------------------------------------------------------------------------

SIZES = [500, 1_000, 2_000, 4_000, 8_000]
REPEATS = 5
INPUT_KINDS = ("random", "sorted", "reversed")


def make_input(rng: random.Random, n: int, kind: str) -> list[int]:
    """Вход размера n одного из трёх классов: random / sorted / reversed."""
    a = [rng.randint(-1000, 1000) for _ in range(n)]
    if kind == "sorted":
        a.sort()
    elif kind == "reversed":
        a.sort(reverse=True)
    return a


def bench(fn, data: list[int]) -> float:
    """Медиана времени выполнения fn(data) по REPEATS запускам, с прогревом."""
    fn(data)  # прогрев — не учитывается
    times = []
    for _ in range(REPEATS):
        t0 = time.perf_counter()
        fn(data)
        times.append(time.perf_counter() - t0)
    return statistics.median(times)


def run_benchmarks(seed: int, sort_fn=quicksort, label: str = "quicksort (ИИ)") -> dict:
    """Замеры sort_fn на трёх классах входов; аварийные завершения фиксируются."""
    print(f"\n--- Шаг 4: бенчмарк на трёх классах входов [{label}] ---")
    rng = random.Random(seed)
    results: dict = {kind: {"sizes": [], "times": [], "errors": []} for kind in INPUT_KINDS}

    for kind in INPUT_KINDS:
        print(f"  Класс входа: {kind}")
        for n in SIZES:
            data = make_input(rng, n, kind)
            try:
                t = bench(sort_fn, data)
                results[kind]["sizes"].append(n)
                results[kind]["times"].append(t)
                print(f"    n={n:>6}  t={t:.6f} c")
            except RecursionError:
                results[kind]["errors"].append(n)
                print(f"    n={n:>6}  RecursionError (превышен лимит глубины стека)")
    return results


def plot_benchmarks(ai_res: dict, fixed_res: dict | None, out_dir: Path) -> None:
    """Построение сравнительных графиков производительности (ИИ-код против исправленного)."""
    if not MATPLOTLIB_AVAILABLE:
        print("Предупреждение: matplotlib недоступен, графики не построены.")
        return

    out_dir.mkdir(parents=True, exist_ok=True)
    ncols = 2 if fixed_res is not None else 1
    fig, axes = plt.subplots(1, ncols, figsize=(7 * ncols, 5.5))
    if ncols == 1:
        axes = [axes]

    colors = {"random": "#1f77b4", "sorted": "#d62728", "reversed": "#ff7f0e"}
    markers = {"random": "o", "sorted": "s", "reversed": "^"}
    labels = {
        "random": "random (случайный)",
        "sorted": "sorted (упорядоченный)",
        "reversed": "reversed (обратный)",
    }

    # Панель 0: Исходный ИИ-код (до исправления)
    ax0 = axes[0]
    for kind in INPUT_KINDS:
        if ai_res[kind]["sizes"]:
            ax0.plot(
                ai_res[kind]["sizes"],
                ai_res[kind]["times"],
                marker=markers[kind],
                color=colors[kind],
                linewidth=2.2,
                label=labels[kind],
            )
        for err_n in ai_res[kind]["errors"]:
            ax0.axvline(err_n, color=colors[kind], linestyle=":", alpha=0.55)
    ax0.set_xscale("log")
    ax0.set_yscale("log")
    ax0.set_title(
        "ИИ-код (dz01-ai-code.py)\nДеградация до O(n²) и RecursionError при n ≥ 2000",
        fontsize=11.5,
        fontweight="bold",
    )
    ax0.set_xlabel("Размер массива n (log)", fontsize=10.5)
    ax0.set_ylabel("Медиана времени (с, log)", fontsize=10.5)
    ax0.grid(True, which="both", linestyle="--", alpha=0.5)
    ax0.legend(fontsize=9)

    # Панель 1: Исправленный код
    if fixed_res is not None:
        ax1 = axes[1]
        for kind in INPUT_KINDS:
            ax1.plot(
                fixed_res[kind]["sizes"],
                fixed_res[kind]["times"],
                marker=markers[kind],
                color=colors[kind],
                linewidth=2.2,
                label=labels[kind],
            )
        ax1.set_xscale("log")
        ax1.set_yscale("log")
        ax1.set_title(
            "Исправленный код (dz01-quicksort-fixed.py)\nСтабильное O(n log n) на всех классах входов",
            fontsize=11.5,
            fontweight="bold",
        )
        ax1.set_xlabel("Размер массива n (log)", fontsize=10.5)
        ax1.set_ylabel("Медиана времени (с, log)", fontsize=10.5)
        ax1.grid(True, which="both", linestyle="--", alpha=0.5)
        ax1.legend(fontsize=9)

    fig.tight_layout()
    out_path = out_dir / "dz01_verification_benchmarks.png"
    fig.savefig(out_path, dpi=160)
    plt.close(fig)
    print(f"\nГрафик верификации сохранён: {out_path}")


# ---------------------------------------------------------------------------
# 5. Самопроверка каркаса (граничные случаи + сверка с эталоном stdlib)
# ---------------------------------------------------------------------------


def self_check() -> None:
    """Проверяет вспомогательные функции до основной верификации."""
    assert is_sorted([]) and is_sorted([7]) and is_sorted([1, 2, 2, 3])
    assert not is_sorted([3, 1, 2])
    assert same_multiset([], []) and same_multiset([2, 1, 2], [1, 2, 2])
    assert not same_multiset([1, 1, 2], [1, 2, 2])
    rng = random.Random(0)
    for _ in range(100):
        a = [rng.randint(-20, 20) for _ in range(rng.randint(0, 30))]
        assert is_sorted(sorted(a))
        assert same_multiset(a, sorted(a))
    print("self_check: OK")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--variant", type=int, required=True, help="номер варианта")
    ap.add_argument(
        "--out",
        type=Path,
        default=None,
        help="каталог для графиков (по умолчанию reports/images)",
    )
    args = ap.parse_args()
    seed = 30 + args.variant
    random.seed(seed)

    self_check()

    print("\n" + "=" * 78)
    print("ЧАСТЬ A. ВЕРИФИКАЦИЯ ИСХОДНОГО ИИ-КОДА (dz01-ai-code.py)")
    print("=" * 78)
    rng = random.Random(seed)
    run_representative_tests(rng, quicksort, "quicksort (ИИ)")
    compare_with_reference(rng, runs=300, sort_fn=quicksort, label="quicksort (ИИ)")
    ai_res = run_benchmarks(seed, quicksort, "quicksort (ИИ)")

    fixed_res = None
    if quicksort_fixed is not None:
        print("\n" + "=" * 78)
        print("ЧАСТЬ B. ПОВТОРНАЯ ВЕРИФИКАЦИЯ ИСПРАВЛЕННОГО КОДА (dz01-quicksort-fixed.py)")
        print("=" * 78)
        rng_fixed = random.Random(seed)
        fails = run_representative_tests(rng_fixed, quicksort_fixed, "quicksort_fixed")
        mismatches, _ = compare_with_reference(
            rng_fixed, runs=300, sort_fn=quicksort_fixed, label="quicksort_fixed"
        )
        assert fails == 0 and mismatches == 0, "Исправленная сортировка не прошла верификацию!"
        fixed_res = run_benchmarks(seed, quicksort_fixed, "quicksort_fixed")

    out_dir = args.out
    if out_dir is None:
        out_dir = Path(__file__).resolve().parent.parent.parent / "reports" / "images"
    plot_benchmarks(ai_res, fixed_res, out_dir)


if __name__ == "__main__":
    main()
