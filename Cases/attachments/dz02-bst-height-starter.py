#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ДЗ 2. Эксперимент: высота BST и деградация операций.

Реализация итеративных операций над бинарным деревом поиска (BST),
верификация инвариантов и измерительных функций, а также вычислительный
эксперимент по сравнению случайного и упорядоченного потоков вставок
(высота, средняя глубина узла и время поиска) на размерах до 10^4.

Запуск:
    python dz02-bst-height-starter.py --variant 21
    python dz02-bst-height-starter.py --variant 21 --out ../../reports/images
"""
from __future__ import annotations

import argparse
from collections import deque
import math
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
# 1. Узел и итеративная вставка
# ---------------------------------------------------------------------------


class Node:
    """Узел BST: ключ и ссылки на левое и правое поддеревья."""

    __slots__ = ("key", "left", "right")

    def __init__(self, key: int) -> None:
        self.key = key
        self.left: Node | None = None
        self.right: Node | None = None


def insert_iter(root: Node | None, key: int) -> Node:
    """Итеративная вставка ключа в BST; возвращает корень дерева.

    Дубликаты игнорируются. Итеративная реализация исключает RecursionError
    при глубине дерева до 10^4 (вырожденный упорядоченный поток).
    Сложность: O(h), память O(1).
    """
    if root is None:
        return Node(key)

    cur = root
    while True:
        if key < cur.key:
            if cur.left is None:
                cur.left = Node(key)
                return root
            cur = cur.left
        elif key > cur.key:
            if cur.right is None:
                cur.right = Node(key)
                return root
            cur = cur.right
        else:
            return root


def build_bst(keys: list[int]) -> Node | None:
    """Строит BST последовательной итеративной вставкой ключей."""
    root: Node | None = None
    for key in keys:
        root = insert_iter(root, key)
    return root


# ---------------------------------------------------------------------------
# 2. Измеряемые величины: высота и средняя глубина узла (итеративно)
# ---------------------------------------------------------------------------


def tree_height(root: Node | None) -> int:
    """Высота дерева: число рёбер на самом длинном пути от корня до листа.

    Пустое дерево: -1; один узел: 0. Реализовано итеративно через BFS.
    """
    if root is None:
        return -1

    height = -1
    queue: deque[Node] = deque([root])
    while queue:
        level_size = len(queue)
        height += 1
        for _ in range(level_size):
            node = queue.popleft()
            if node.left is not None:
                queue.append(node.left)
            if node.right is not None:
                queue.append(node.right)
    return height


def sum_depths(root: Node | None) -> int:
    """Сумма глубин всех узлов (глубина корня — 0). Итеративно."""
    if root is None:
        return 0

    total = 0
    stack: list[tuple[Node, int]] = [(root, 0)]
    while stack:
        node, depth = stack.pop()
        total += depth
        if node.left is not None:
            stack.append((node.left, depth + 1))
        if node.right is not None:
            stack.append((node.right, depth + 1))
    return total


def count_nodes(root: Node | None) -> int:
    """Число узлов дерева. Итеративно."""
    if root is None:
        return 0

    count = 0
    stack: list[Node] = [root]
    while stack:
        node = stack.pop()
        count += 1
        if node.left is not None:
            stack.append(node.left)
        if node.right is not None:
            stack.append(node.right)
    return count


def avg_depth(root: Node | None) -> float:
    """Средняя глубина узла: sum_depths / count_nodes (0.0 для пустого)."""
    n = count_nodes(root)
    if n == 0:
        return 0.0
    return sum_depths(root) / n


def inorder_keys(root: Node | None) -> list[int]:
    """Ключи in-order-обхода (итеративно, с явным стеком) — для верификации."""
    res: list[int] = []
    stack: list[Node] = []
    cur = root
    while cur is not None or stack:
        while cur is not None:
            stack.append(cur)
            cur = cur.left
        cur = stack.pop()
        res.append(cur.key)
        cur = cur.right
    return res


# ---------------------------------------------------------------------------
# 3. Верификация (шаги 1–3 методики docs/ai-verification.md)
# ---------------------------------------------------------------------------


def self_check() -> None:
    """Граничные деревья, аналитические значения, сверка с эталоном sorted()."""
    assert tree_height(None) == -1
    assert avg_depth(None) == 0.0
    assert count_nodes(None) == 0
    assert inorder_keys(None) == []

    single = build_bst([42])
    assert tree_height(single) == 0
    assert avg_depth(single) == 0.0
    assert count_nodes(single) == 1
    assert inorder_keys(single) == [42]

    small = build_bst([2, 1, 3])
    assert tree_height(small) == 1
    assert sum_depths(small) == 2
    assert avg_depth(small) == 2 / 3

    n = 100
    degenerate = build_bst(list(range(1, n + 1)))
    assert tree_height(degenerate) == n - 1
    assert avg_depth(degenerate) == (n - 1) / 2

    rng = random.Random(0)
    for _ in range(200):
        keys = rng.sample(range(-1000, 1000), rng.randint(1, 60))
        root = build_bst(keys)
        assert inorder_keys(root) == sorted(keys)
        assert count_nodes(root) == len(keys)
    print("self_check: OK (граничные тесты, аналитика и сверка с sorted() пройдены)")


# ---------------------------------------------------------------------------
# 4. Эксперимент и замеры (методика — docs/reproducibility.md)
# ---------------------------------------------------------------------------

SIZES = [100, 300, 1_000, 3_000, 10_000]
REPEATS = 5
N_QUERIES = 500


def random_keys(n: int, rng: random.Random) -> list[int]:
    """n уникальных случайных ключей (детерминированно по seed варианта)."""
    return rng.sample(range(10 * n), n)


def ordered_keys(n: int) -> list[int]:
    """n упорядоченных ключей 1..n — худший поток вставок для BST."""
    return list(range(1, n + 1))


def bench_search(root: Node | None, queries: list[int]) -> float:
    """Медиана времени поиска всех ключей queries по REPEATS запускам."""

    def run() -> None:
        for q in queries:
            node = root
            while node is not None and node.key != q:
                node = node.left if q < node.key else node.right

    run()  # прогрев — не учитывается
    times = []
    for _ in range(REPEATS):
        t0 = time.perf_counter()
        run()
        times.append(time.perf_counter() - t0)
    return statistics.median(times)


def plot_results(results: dict, out_dir: Path) -> None:
    """Построение графиков высоты h(n), средней глубины и времени поиска."""
    if not MATPLOTLIB_AVAILABLE:
        print("Предупреждение: matplotlib недоступен, графики не построены.")
        return

    out_dir.mkdir(parents=True, exist_ok=True)
    sizes = results["sizes"]
    log2_vals = [math.log2(n) for n in sizes]
    avl_bound = [1.44 * math.log2(n) for n in sizes]
    rand_theory = [2.99 * math.log2(n) for n in sizes]
    linear_bound = [n - 1 for n in sizes]
    avg_linear = [(n - 1) / 2 for n in sizes]

    fig, axes = plt.subplots(1, 3, figsize=(16.5, 5.2))

    # Панель 0: Высота дерева h(n) (log-log)
    ax0 = axes[0]
    ax0.plot(sizes, results["h_ord"], marker="s", color="#d62728", linewidth=2.2, label="h (упорядоченный)")
    ax0.plot(sizes, linear_bound, linestyle=":", color="#8c1515", linewidth=1.6, label="Теория n - 1")
    ax0.plot(sizes, results["h_rand"], marker="o", color="#1f77b4", linewidth=2.2, label="h (случайный)")
    ax0.plot(sizes, rand_theory, linestyle="--", color="#1f77b4", alpha=0.65, label="Теория ~2.99·log₂(n)")
    ax0.plot(sizes, avl_bound, linestyle="-.", color="#2ca02c", linewidth=1.8, label="Гарантия AVL 1.44·log₂(n)")
    ax0.plot(sizes, log2_vals, linestyle=":", color="#7f7f7f", linewidth=1.6, label="Нижняя грань log₂(n)")
    ax0.set_xscale("log")
    ax0.set_yscale("log")
    ax0.set_title("Высота дерева h(n)\nна фоне log₂(n) и n (log-log)", fontsize=11.5, fontweight="bold")
    ax0.set_xlabel("Число узлов n (log)", fontsize=10)
    ax0.set_ylabel("Высота h (log)", fontsize=10)
    ax0.grid(True, which="both", linestyle="--", alpha=0.5)
    ax0.legend(fontsize=8.2, loc="upper left")

    # Панель 1: Средняя глубина узла d(n) (log-log)
    ax1 = axes[1]
    ax1.plot(sizes, results["d_ord"], marker="s", color="#d62728", linewidth=2.2, label="d_avg (упорядоченный)")
    ax1.plot(sizes, avg_linear, linestyle=":", color="#8c1515", linewidth=1.6, label="Теория (n - 1) / 2")
    ax1.plot(sizes, results["d_rand"], marker="o", color="#1f77b4", linewidth=2.2, label="d_avg (случайный)")
    ax1.plot(sizes, log2_vals, linestyle="--", color="#2ca02c", linewidth=1.6, label="Опора log₂(n)")
    ax1.set_xscale("log")
    ax1.set_yscale("log")
    ax1.set_title("Средняя глубина узла d(n)\n(определяет среднее число шагов поиска)", fontsize=11.5, fontweight="bold")
    ax1.set_xlabel("Число узлов n (log)", fontsize=10)
    ax1.set_ylabel("Средняя глубина узла (log)", fontsize=10)
    ax1.grid(True, which="both", linestyle="--", alpha=0.5)
    ax1.legend(fontsize=8.5, loc="upper left")

    # Панель 2: Время поиска серии из 500 запросов (log-log)
    ax2 = axes[2]
    ax2.plot(sizes, results["t_ord"], marker="s", color="#d62728", linewidth=2.2, label="Поиск (упорядоченный, O(n))")
    ax2.plot(sizes, results["t_rand"], marker="o", color="#1f77b4", linewidth=2.2, label="Поиск (случайный, O(log n))")
    ax2.set_xscale("log")
    ax2.set_yscale("log")
    ax2.set_title(f"Деградация поиска ({N_QUERIES} запросов)\nУпорядоченный поток против случайного", fontsize=11.5, fontweight="bold")
    ax2.set_xlabel("Число узлов n (log)", fontsize=10)
    ax2.set_ylabel("Время серии поисков (с, log)", fontsize=10)
    ax2.grid(True, which="both", linestyle="--", alpha=0.5)
    ax2.legend(fontsize=8.5, loc="upper left")

    fig.tight_layout()
    out_path = out_dir / "dz02_bst_height_and_depth.png"
    fig.savefig(out_path, dpi=160)
    plt.close(fig)
    print(f"\nГрафик эксперимента ДЗ 2 сохранён: {out_path}")


def run_experiment(seed: int, out_dir: Path | None = None) -> dict:
    """Таблица и графики: n, высота, средняя глубина и время поиска для двух потоков."""
    rng = random.Random(seed)
    results: dict = {
        "sizes": [],
        "h_rand": [],
        "d_rand": [],
        "h_ord": [],
        "d_ord": [],
        "t_rand": [],
        "t_ord": [],
    }

    print("\n" + "=" * 88)
    print(f"ЭКСПЕРИМЕНТ ДЗ 2: ВЫСОТА BST И ДЕГРАДАЦИЯ ОПЕРАЦИЙ (seed = {seed})")
    print("=" * 88)
    header = (
        f"{'n':>7} | {'h_случ':>6} | {'d_случ':>7} | {'h_упор':>6} | {'d_упор':>7} | "
        f"{'log2(n)':>7} | {'t_случ (с)':>10} | {'t_упор (с)':>10}"
    )
    print(header)
    print("-" * 88)

    for n in SIZES:
        r_keys = random_keys(n, rng)
        o_keys = ordered_keys(n)
        root_rand = build_bst(r_keys)
        root_ord = build_bst(o_keys)

        h_r = tree_height(root_rand)
        d_r = avg_depth(root_rand)
        h_o = tree_height(root_ord)
        d_o = avg_depth(root_ord)

        q_rand = [rng.choice(r_keys) for _ in range(N_QUERIES)]
        q_ord = [rng.choice(o_keys) for _ in range(N_QUERIES)]
        t_r = bench_search(root_rand, q_rand)
        t_o = bench_search(root_ord, q_ord)

        results["sizes"].append(n)
        results["h_rand"].append(h_r)
        results["d_rand"].append(d_r)
        results["h_ord"].append(h_o)
        results["d_ord"].append(d_o)
        results["t_rand"].append(t_r)
        results["t_ord"].append(t_o)

        print(
            f"{n:>7} | {h_r:>6} | {d_r:>7.2f} | {h_o:>6} | {d_o:>7.1f} | "
            f"{math.log2(n):>7.2f} | {t_r:>10.6f} | {t_o:>10.6f}"
        )

    if out_dir is not None:
        plot_results(results, out_dir)

    return results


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

    out_dir = args.out
    if out_dir is None:
        out_dir = Path(__file__).resolve().parent.parent.parent / "reports" / "images"

    run_experiment(seed, out_dir)


if __name__ == "__main__":
    main()
