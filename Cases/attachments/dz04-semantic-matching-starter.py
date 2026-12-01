#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ДЗ 4. Кейс hh.ru «Семантический подбор резюме и вакансий».

Реализация точного поиска k ближайших соседей по косинусной близости
и приближённого ускорения методом LSH (случайные гиперплоскости)
на собственной хеш-таблице с цепочками (по образцу ЛР 8).

Запуск:
    python dz04-semantic-matching-starter.py --variant 21
    python dz04-semantic-matching-starter.py --variant 21 --out ../../reports/images
"""
from __future__ import annotations

import argparse
import csv
import json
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

Vector = list[float]

# ---------------------------------------------------------------------------
# 0. Параметры эксперимента
# ---------------------------------------------------------------------------

DIM = 24                 # размерность векторов (в данных варианта: 24)
N_CLUSTERS = 8           # число кластеров-«профессий»
K = 10                   # k ближайших вакансий для каждого резюме
M_BITS = [4, 8, 12, 16]  # число гиперплоскостей (бит подписи) для сравнения
REPEATS = 5              # повторов на замер (методика — docs/reproducibility.md)


def make_clustered_vectors(
    rng: random.Random, count: int, dim: int = DIM, n_clusters: int = N_CLUSTERS
) -> list[Vector]:
    """Отладочные псевдо-эмбеддинги: центр случайной «профессии» + гауссов шум."""
    centers = [[rng.gauss(0.0, 1.0) for _ in range(dim)] for _ in range(n_clusters)]
    vectors: list[Vector] = []
    for _ in range(count):
        center = centers[rng.randrange(n_clusters)]
        vectors.append([x + rng.gauss(0.0, 0.35) for x in center])
    return vectors


def load_embeddings_csv(path: Path) -> tuple[list[str], list[Vector]]:
    """Загрузка векторов из CSV (первая колонка id, далее координаты)."""
    ids: list[str] = []
    vectors: list[Vector] = []
    with open(path, encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        _header = next(reader, None)
        for row in reader:
            if not row:
                continue
            ids.append(row[0])
            vectors.append([float(x) for x in row[1:]])
    return ids, vectors


# ---------------------------------------------------------------------------
# 1. Точный поиск: косинусная близость и линейный скан
# ---------------------------------------------------------------------------


def cosine_similarity(u: Vector, v: Vector) -> float:
    """Косинусная близость ненулевых векторов u и v.

    Сложность: O(d), где d — размерность векторов.
    """
    dot = math.fsum(x * y for x, y in zip(u, v))
    norm_u = math.sqrt(math.fsum(x * x for x in u))
    norm_v = math.sqrt(math.fsum(y * y for y in v))
    if norm_u == 0.0 or norm_v == 0.0:
        return 0.0
    return dot / (norm_u * norm_v)


def exact_top_k(query: Vector, base: list[Vector], k: int) -> list[int]:
    """Линейный скан: индексы k ближайших к query векторов base.

    Порядок — по убыванию косинусной близости; при равенстве — меньший индекс.
    Сложность: O(N * d + N log N) на один запрос (N = len(base), d = dim).
    """
    if k <= 0 or not base:
        return []
    scored = [(-cosine_similarity(query, vec), idx) for idx, vec in enumerate(base)]
    scored.sort()
    return [idx for _neg_sim, idx in scored[:k]]


# ---------------------------------------------------------------------------
# 2. Ускорение: LSH-подпись случайными гиперплоскостями
#    + собственная хеш-таблица бакетов (по образцу ЛР 8)
# ---------------------------------------------------------------------------


def random_hyperplanes(m: int, dim: int, rng: random.Random) -> list[Vector]:
    """m случайных гиперплоскостей: нормали размерности dim (гауссовы координаты)."""
    return [[rng.gauss(0.0, 1.0) for _ in range(dim)] for _ in range(m)]


def lsh_signature(v: Vector, planes: list[Vector]) -> int:
    """LSH-подпись вектора: целое из m бит.

    Бит i равен 1, если скалярное произведение v с i-й гиперплоскостью >= 0,
    иначе 0. Подпись инвариантна к положительному масштабированию вектора.
    """
    sig = 0
    for plane in planes:
        dot = math.fsum(x * p for x, p in zip(v, plane))
        sig = (sig << 1) | (1 if dot >= 0.0 else 0)
    return sig


class BucketHashTable:
    """Хеш-таблица «подпись -> список индексов векторов», метод цепочек.

    Собственная реализация по образцу ЛР 8 (без dict).
    """

    def __init__(self, n_slots: int = 1024) -> None:
        if n_slots <= 0:
            raise ValueError("n_slots должен быть положительным")
        self._slots: list[list[tuple[int, list[int]]]] = [[] for _ in range(n_slots)]

    def _slot_index(self, signature: int) -> int:
        """Номер слота для целочисленной подписи (мультипликативный хеш). O(1)."""
        return ((signature * 2654435761) & 0xFFFFFFFF) % len(self._slots)

    def add(self, signature: int, index: int) -> None:
        """Добавить индекс вектора в бакет его подписи. Средняя сложность: O(1)."""
        slot = self._slots[self._slot_index(signature)]
        for existing_sig, indices in slot:
            if existing_sig == signature:
                indices.append(index)
                return
        slot.append((signature, [index]))

    def get(self, signature: int) -> list[int]:
        """Список индексов бакета подписи; пустой список, если бакета нет. O(1) среднее."""
        slot = self._slots[self._slot_index(signature)]
        for existing_sig, indices in slot:
            if existing_sig == signature:
                return indices
        return []


def lsh_top_k(
    query: Vector,
    base: list[Vector],
    k: int,
    planes: list[Vector],
    table: BucketHashTable,
) -> list[int]:
    """Приближённый поиск: кандидаты — бакет подписи запроса, далее точный отбор.

    Сложность запроса: O(m * d + B * d + B log B), где B — размер бакета
    (в среднем N / 2^m при равномерном распределении подписей).
    """
    if k <= 0 or not base:
        return []
    sig = lsh_signature(query, planes)
    candidates = table.get(sig)
    if not candidates:
        return []
    scored = [(-cosine_similarity(query, base[idx]), idx) for idx in candidates]
    scored.sort()
    return [idx for _neg_sim, idx in scored[:k]]


def recall_at_k(exact_ids: list[int], approx_ids: list[int]) -> float:
    """Доля точных top-k ответов, найденных приближённым поиском (0.0–1.0)."""
    if not exact_ids:
        return 1.0
    return len(set(exact_ids) & set(approx_ids)) / len(exact_ids)


# ---------------------------------------------------------------------------
# 3. Репрезентативные тесты и сверка с эталоном (шаги 1–3 методики верификации)
# ---------------------------------------------------------------------------


def _reference_cosine(u: Vector, v: Vector) -> float:
    """Эталон из стандартной библиотеки: косинус через math.fsum и math.sqrt."""
    dot = math.fsum(x * y for x, y in zip(u, v))
    norm_u = math.sqrt(math.fsum(x * x for x in u))
    norm_v = math.sqrt(math.fsum(y * y for y in v))
    return dot / (norm_u * norm_v)


def _reference_top_k(query: Vector, base: list[Vector], k: int) -> list[int]:
    """Эталон точного поиска: sorted() по убыванию косинуса, при равенстве — индекс."""
    order = sorted(
        range(len(base)),
        key=lambda i: (-_reference_cosine(query, base[i]), i),
    )
    return order[:k]


def self_check() -> None:
    """Граничные и типовые случаи + сверка с эталонами из стандартной библиотеки."""
    assert math.isclose(cosine_similarity([1.0, 0.0], [2.0, 0.0]), 1.0)
    assert math.isclose(cosine_similarity([1.0, 0.0], [0.0, 3.0]), 0.0, abs_tol=1e-12)
    assert math.isclose(cosine_similarity([1.0, 2.0], [-1.0, -2.0]), -1.0)

    assert exact_top_k([1.0, 0.0], [[5.0, 0.0]], 1) == [0]
    assert exact_top_k([1.0, 0.0], [[1.0, 1.0], [1.0, 0.1]], 5) == [1, 0]
    assert exact_top_k([1.0, 0.0], [], 3) == []

    rng = random.Random(0)
    for _ in range(200):
        base = [
            [rng.gauss(0.0, 1.0) for _ in range(5)]
            for _ in range(rng.randint(1, 40))
        ]
        query = [rng.gauss(0.0, 1.0) for _ in range(5)]
        k = rng.randint(1, len(base) + 2)
        assert exact_top_k(query, base, k) == _reference_top_k(query, base, k)

    planes = random_hyperplanes(6, 5, random.Random(2))
    assert len(planes) == 6 and all(len(p) == 5 for p in planes)
    vec = [0.5, -1.0, 2.0, 0.1, -0.3]
    sig = lsh_signature(vec, planes)
    assert 0 <= sig < 2 ** 6
    assert lsh_signature([2.0 * x for x in vec], planes) == sig

    table = BucketHashTable(n_slots=8)
    reference: dict[int, list[int]] = {}
    rng = random.Random(1)
    for idx in range(300):
        signature = rng.randrange(64)
        table.add(signature, idx)
        reference.setdefault(signature, []).append(idx)
    for signature in range(64):
        assert table.get(signature) == reference.get(signature, [])

    assert recall_at_k([1, 2, 3, 4], [1, 2, 3, 4]) == 1.0
    assert recall_at_k([1, 2, 3, 4], [5, 6, 7, 8]) == 0.0
    assert recall_at_k([1, 2, 3, 4], [1, 2, 9, 9]) == 0.5
    print("self_check: OK (все тесты и сверка с эталонами пройдены)")


# ---------------------------------------------------------------------------
# 4. Эксперимент: время запроса и recall@k при разных m
# ---------------------------------------------------------------------------


def bench_per_query(fn, queries: list[Vector]) -> float:
    """Медиана времени одного запроса по REPEATS прогонам серии, с прогревом."""
    fn(queries[0])  # прогрев — не учитывается
    times = []
    for _ in range(REPEATS):
        t0 = time.perf_counter()
        for q in queries:
            fn(q)
        times.append((time.perf_counter() - t0) / len(queries))
    return statistics.median(times)


def plot_experiment(
    t_exact_ms: float,
    lsh_rows: list[dict],
    out_dir: Path,
) -> None:
    """Построение графика компромисса «скорость — полнота» и влияния m."""
    if not MATPLOTLIB_AVAILABLE:
        print("Предупреждение: matplotlib недоступен, графики не построены.")
        return

    out_dir.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.2))

    # Панель 0: Парето-кривая «время запроса — recall@K»
    ax0 = axes[0]
    times_ms = [r["t_ms"] for r in lsh_rows]
    recalls = [r["recall"] for r in lsh_rows]
    ms = [r["m"] for r in lsh_rows]

    ax0.plot(times_ms, recalls, marker="o", linewidth=2.2, color="#1f77b4", label="LSH (m = 4, 8, 12, 16)")
    ax0.scatter([t_exact_ms], [1.0], marker="*", s=220, color="#d62728", zorder=5, label="Точный скан (recall = 1.0)")
    for m_val, x_t, y_r in zip(ms, times_ms, recalls):
        ax0.annotate(
            f"m={m_val}",
            (x_t, y_r),
            textcoords="offset points",
            xytext=(6, -12 if m_val == 4 else 6),
            fontsize=9.5,
            fontweight="bold",
        )
    ax0.annotate(
        "Exact",
        (t_exact_ms, 1.0),
        textcoords="offset points",
        xytext=(-28, -14),
        fontsize=9.5,
        fontweight="bold",
        color="#d62728",
    )
    ax0.set_title("Компромисс «скорость — полнота»\n(LSH против точного линейного скана)", fontsize=11.5, fontweight="bold")
    ax0.set_xlabel("Время 1 запроса (мс)", fontsize=10.5)
    ax0.set_ylabel(f"Recall@{K}", fontsize=10.5)
    ax0.set_ylim(-0.05, 1.08)
    ax0.grid(True, linestyle="--", alpha=0.5)
    ax0.legend(fontsize=9, loc="lower right")

    # Панель 1: Ускорение и средний размер бакета от m
    ax1 = axes[1]
    speedups = [t_exact_ms / r["t_ms"] for r in lsh_rows]
    avg_buckets = [r["avg_cand"] for r in lsh_rows]

    line1 = ax1.plot(ms, speedups, marker="s", linewidth=2.2, color="#2ca02c", label="Ускорение (раз, к точному)")
    ax1.set_xlabel("Число гиперплоскостей m (бит подписи)", fontsize=10.5)
    ax1.set_ylabel("Ускорение (раз)", fontsize=10.5, color="#2ca02c")
    ax1.tick_params(axis="y", labelcolor="#2ca02c")
    ax1.set_xticks(ms)
    ax1.grid(True, linestyle="--", alpha=0.5)

    ax2 = ax1.twinx()
    line2 = ax2.plot(ms, avg_buckets, marker="^", linestyle="--", linewidth=2.0, color="#ff7f0e", label="Среднее число кандидатов")
    ax2.set_ylabel("Кандидатов в бакете", fontsize=10.5, color="#ff7f0e")
    ax2.tick_params(axis="y", labelcolor="#ff7f0e")

    lines = line1 + line2
    labels = [l.get_label() for l in lines]
    ax1.legend(lines, labels, fontsize=8.8, loc="center right")
    ax1.set_title("Влияние числа гиперплоскостей m\nна ускорение и число кандидатов", fontsize=11.5, fontweight="bold")

    fig.tight_layout()
    out_path = out_dir / "dz04_lsh_speed_recall.png"
    fig.savefig(out_path, dpi=160)
    plt.close(fig)
    print(f"\nГрафик ДЗ 4 сохранён: {out_path}")


def run_experiment(seed: int, data_dir: Path | None = None, out_dir: Path | None = None) -> None:
    """Вычислительный эксперимент на данных варианта (или синтетике)."""
    rng = random.Random(seed)
    gt_matches: dict[str, set[str]] | None = None
    resume_ids: list[str] = []
    vacancy_ids: list[str] = []

    if data_dir is not None and (data_dir / "embeddings_vacancies.csv").is_file():
        vacancy_ids, vacancies = load_embeddings_csv(data_dir / "embeddings_vacancies.csv")
        resume_ids, all_resumes = load_embeddings_csv(data_dir / "embeddings_resumes.csv")
        dim = len(vacancies[0])
        resumes = all_resumes[:200]
        resume_ids = resume_ids[:200]
        gt_path = data_dir / "embeddings_ground_truth.json"
        if gt_path.is_file():
            raw_gt = json.loads(gt_path.read_text(encoding="utf-8"))
            gt_matches = {k: set(v) for k, v in raw_gt["matches"].items()}
        source_label = f"данные варианта ({data_dir.name}: {len(vacancies)} вакансий, {len(resumes)} запросов, d={dim})"
    else:
        dim = DIM
        vacancies = make_clustered_vectors(rng, 2_000, dim=dim)
        resumes = make_clustered_vectors(rng, 200, dim=dim)
        source_label = f"встроенный генератор ({len(vacancies)} вакансий, {len(resumes)} запросов, d={dim})"

    print("\n" + "=" * 82)
    print(f"ЭКСПЕРИМЕНТ ДЗ 4: СЕМАНТИЧЕСКИЙ ПОДБОР hh.ru (seed={seed})")
    print(f"Источник: {source_label}")
    print("=" * 82)

    exact_answers = [exact_top_k(q, vacancies, K) for q in resumes]
    t_exact = bench_per_query(lambda q: exact_top_k(q, vacancies, K), resumes)
    t_exact_ms = t_exact * 1e3

    if gt_matches is not None:
        cluster_hits = []
        for r_id, top_idxs in zip(resume_ids, exact_answers):
            relevant = gt_matches[r_id]
            hits = sum(1 for idx in top_idxs if vacancy_ids[idx] in relevant) / K
            cluster_hits.append(hits)
        print(f"Точность попадания точного top-{K} в кластер профессии (ground truth): {statistics.fmean(cluster_hits):.4f}")

    print(f"\n{'Метод':<15} | {'t_запрос (мс)':>13} | {'Ускорение':>10} | {f'Recall@{K}':>10} | {'Ср. кандидатов':>14} | {'t_индекс (мс)':>13}")
    print("-" * 86)
    print(f"{'Линейный скан':<15} | {t_exact_ms:>13.3f} | {'1.00x':>10} | {'1.000':>10} | {len(vacancies):>14.1f} | {'0.00':>13}")

    lsh_rows: list[dict] = []
    for m in M_BITS:
        planes = random_hyperplanes(m, dim, rng)
        table = BucketHashTable(n_slots=max(1024, 2 ** min(m, 14)))

        t_idx0 = time.perf_counter()
        for j, v in enumerate(vacancies):
            table.add(lsh_signature(v, planes), j)
        t_index_ms = (time.perf_counter() - t_idx0) * 1e3

        t_lsh = bench_per_query(lambda q: lsh_top_k(q, vacancies, K, planes, table), resumes)
        t_lsh_ms = t_lsh * 1e3

        recalls = []
        cand_sizes = []
        for i, q in enumerate(resumes):
            sig = lsh_signature(q, planes)
            cand_sizes.append(len(table.get(sig)))
            approx = lsh_top_k(q, vacancies, K, planes, table)
            recalls.append(recall_at_k(exact_answers[i], approx))

        mean_recall = statistics.fmean(recalls)
        mean_cand = statistics.fmean(cand_sizes)
        speedup = t_exact_ms / t_lsh_ms

        lsh_rows.append({
            "m": m,
            "t_ms": t_lsh_ms,
            "recall": mean_recall,
            "avg_cand": mean_cand,
            "t_index_ms": t_index_ms,
        })
        print(
            f"{f'LSH m = {m}':<15} | {t_lsh_ms:>13.3f} | {f'{speedup:.2f}x':>10} | "
            f"{mean_recall:>10.3f} | {mean_cand:>14.1f} | {t_index_ms:>13.2f}"
        )

    if out_dir is not None:
        plot_experiment(t_exact_ms, lsh_rows, out_dir)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--variant", type=int, required=True, help="номер варианта")
    ap.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="каталог с embeddings_*.csv (по умолчанию data/generated)",
    )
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

    repo_root = Path(__file__).resolve().parent.parent.parent
    data_dir = args.data_dir if args.data_dir is not None else repo_root / "data" / "generated"
    out_dir = args.out if args.out is not None else repo_root / "reports" / "images"

    run_experiment(seed, data_dir=data_dir, out_dir=out_dir)


if __name__ == "__main__":
    main()
