#!/usr/bin/env python3
"""Compute the relative L2 error of bed elevation between two HDF5 files."""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import h5py
import numpy as np


BED_KEYWORDS = (
    "bed",
    "bottom",
    "bottomel",
    "bottom_elevation",
    "bed_elevation",
    "elev",
    "elevation",
    "zb",
    "zbed",
)

KNOWN_BED_PATHS = (
    "/NodesAll/Coordnts",
    "/RESULTS/CellsAll/BottomEl",
    "/RESULTS/CellsAll/BottomElevation",
    "/RESULTS/CellsAll/BedElevation",
    "/RESULTS/CellsAll/Bottom",
    "/RESULTS/CellsAll/Bed",
    "/CellsAll/BottomEl",
    "/CellsAll/BottomElevation",
    "/CellsAll/BedElevation",
    "/CellsAll/Bottom",
    "/CellsAll/Bed",
)


@dataclass(frozen=True)
class ErrorMetrics:
    time: float
    timestep: str
    dataset: str
    count: int
    relative_l2: float
    absolute_l2: float
    benchmark_l2: float
    max_abs_error: float
    mean_abs_error: float
    rms_error: float


def iter_dataset_paths(h5: h5py.File) -> Iterable[str]:
    paths: list[str] = []

    def visitor(name: str, obj) -> None:
        if isinstance(obj, h5py.Dataset):
            paths.append("/" + name)

    h5.visititems(visitor)
    return paths


def normalize_h5_path(path: str) -> str:
    normalized = path if path.startswith("/") else "/" + path
    return normalized.rstrip("/") or "/"


def looks_like_bed_dataset(path: str) -> bool:
    lower = path.lower().replace("-", "_")
    if path in KNOWN_BED_PATHS:
        return True
    return any(keyword in lower for keyword in BED_KEYWORDS)


def common_bed_candidates(path_a: Path, path_b: Path) -> list[str]:
    with h5py.File(path_a, "r") as fa, h5py.File(path_b, "r") as fb:
        datasets_a = set(iter_dataset_paths(fa))
        datasets_b = set(iter_dataset_paths(fb))

    common = sorted(path for path in datasets_a & datasets_b if looks_like_bed_dataset(path))
    known = [path for path in KNOWN_BED_PATHS if path in common]
    rest = [path for path in common if path not in known]
    return known + rest


def resolve_dataset(path_a: Path, path_b: Path, dataset: str | None) -> str:
    if dataset:
        return normalize_h5_path(dataset)

    candidates = common_bed_candidates(path_a, path_b)
    if not candidates:
        raise ValueError(
            "Could not auto-detect a common bed-elevation dataset. "
            "Pass --dataset explicitly, for example "
            "'--dataset /NodesAll/Coordnts --column 2'."
        )
    if len(candidates) > 1:
        formatted = "\n  ".join(candidates)
        raise ValueError(
            "Multiple common bed-elevation candidates were found. "
            "Pass one with --dataset:\n  " + formatted
        )
    return candidates[0]


def natural_key(value: str) -> tuple[int, int | str]:
    return (0, int(value)) if value.isdigit() else (1, value)


def common_series_datasets(path_a: Path, path_b: Path, dataset_or_group: str) -> list[tuple[str, str]]:
    """Return (timestep_name, dataset_path) pairs common to both files."""
    with h5py.File(path_a, "r") as fa, h5py.File(path_b, "r") as fb:
        if dataset_or_group not in fa:
            raise KeyError(f"Path not found in {path_a}: {dataset_or_group}")
        if dataset_or_group not in fb:
            raise KeyError(f"Path not found in {path_b}: {dataset_or_group}")

        obj_a = fa[dataset_or_group]
        obj_b = fb[dataset_or_group]

        if isinstance(obj_a, h5py.Dataset) and isinstance(obj_b, h5py.Dataset):
            return [("", dataset_or_group)]
        if not isinstance(obj_a, h5py.Group) or not isinstance(obj_b, h5py.Group):
            raise TypeError(
                f"Path {dataset_or_group} must be the same kind of HDF5 object in both files"
            )

        child_names = sorted(set(obj_a.keys()) & set(obj_b.keys()), key=natural_key)
        pairs = []
        for child_name in child_names:
            child_a = obj_a[child_name]
            child_b = obj_b[child_name]
            if isinstance(child_a, h5py.Dataset) and isinstance(child_b, h5py.Dataset):
                pairs.append((child_name, f"{dataset_or_group}/{child_name}"))

    if not pairs:
        raise ValueError(f"No common child datasets found under group {dataset_or_group}")
    return pairs


def take_column(data: np.ndarray, column: int, axis: str) -> np.ndarray:
    if column < 0:
        raise ValueError("--column must be a non-negative 0-based index")

    if data.ndim < 2:
        raise ValueError("--column requires an array with at least 2 dimensions")

    if axis == "first":
        if column >= data.shape[0]:
            raise ValueError(f"Column {column} is outside first axis with size {data.shape[0]}")
        return np.take(data, column, axis=0)

    if axis == "last":
        if column >= data.shape[-1]:
            raise ValueError(f"Column {column} is outside last axis with size {data.shape[-1]}")
        return np.take(data, column, axis=-1)

    if column < data.shape[-1]:
        return np.take(data, column, axis=-1)
    if column < data.shape[0]:
        return np.take(data, column, axis=0)
    raise ValueError(
        f"Column {column} is outside both first axis size {data.shape[0]} "
        f"and last axis size {data.shape[-1]}"
    )


def read_bed_values(h5_path: Path, dataset: str, column: int | None, axis: str) -> np.ndarray:
    with h5py.File(h5_path, "r") as h5:
        if dataset not in h5:
            raise KeyError(f"Dataset not found in {h5_path}: {dataset}")
        data = np.asarray(h5[dataset][()])

    if not np.issubdtype(data.dtype, np.number):
        raise TypeError(f"Dataset {dataset} in {h5_path} is not numeric")

    if column is not None:
        data = take_column(data, column, axis)
    elif data.ndim > 1 and 1 in data.shape:
        data = np.squeeze(data)
    elif data.ndim > 1:
        raise ValueError(
            f"Dataset {dataset} has shape {data.shape}. Pass --column to select "
            "the bed-elevation component."
        )

    values = np.asarray(data, dtype=float).reshape(-1)
    if values.size == 0:
        raise ValueError(f"Dataset {dataset} in {h5_path} has no values")
    return values


def read_time_values(h5_path: Path, time_dataset: str | None) -> np.ndarray | None:
    if not time_dataset:
        return None

    with h5py.File(h5_path, "r") as h5:
        time_path = normalize_h5_path(time_dataset)
        if time_path not in h5:
            raise KeyError(f"Time dataset not found in {h5_path}: {time_path}")
        values = np.asarray(h5[time_path][()], dtype=float).reshape(-1)

    if values.size == 0:
        raise ValueError(f"Time dataset {time_path} in {h5_path} has no values")
    return values


def scalar_dataset_time(h5_path: Path, dataset: str) -> float | None:
    time_attr_names = ("time", "Time", "t", "T")
    with h5py.File(h5_path, "r") as h5:
        if dataset not in h5:
            return None
        attrs = h5[dataset].attrs
        for attr_name in time_attr_names:
            if attr_name not in attrs:
                continue
            value = np.asarray(attrs[attr_name]).reshape(-1)
            if value.size == 1:
                try:
                    return float(value[0])
                except (TypeError, ValueError):
                    return None
    return None


def resolve_time(
    h5_path: Path,
    dataset: str,
    timestep: str,
    index: int,
    time_values: np.ndarray | None,
) -> float:
    if time_values is not None:
        if index >= time_values.size:
            raise ValueError(
                f"Time dataset has {time_values.size} values, but series needs index {index}"
            )
        return float(time_values[index])

    attr_time = scalar_dataset_time(h5_path, dataset)
    if attr_time is not None:
        return attr_time

    if timestep:
        try:
            return float(timestep)
        except ValueError:
            pass
    return float(index)


def compute_error(
    h5_path: Path,
    benchmark_h5_path: Path,
    dataset: str,
    column: int | None,
    axis: str,
    time: float = 0.0,
    timestep: str = "",
) -> ErrorMetrics:
    bed = read_bed_values(h5_path, dataset, column, axis)
    benchmark = read_bed_values(benchmark_h5_path, dataset, column, axis)

    if bed.shape != benchmark.shape:
        raise ValueError(
            "Selected bed-elevation arrays have different lengths: "
            f"{h5_path} -> {bed.shape[0]}, {benchmark_h5_path} -> {benchmark.shape[0]}"
        )

    finite = np.isfinite(bed) & np.isfinite(benchmark)
    if not np.any(finite):
        raise ValueError("Selected bed-elevation arrays have no matching finite values")
    bed = bed[finite]
    benchmark = benchmark[finite]

    error = bed - benchmark
    absolute_l2 = float(np.linalg.norm(error))
    benchmark_l2 = float(np.linalg.norm(benchmark))
    if benchmark_l2 == 0.0:
        raise ZeroDivisionError("Benchmark bed-elevation L2 norm is zero")

    return ErrorMetrics(
        time=time,
        timestep=timestep,
        dataset=dataset,
        count=int(bed.size),
        relative_l2=absolute_l2 / benchmark_l2,
        absolute_l2=absolute_l2,
        benchmark_l2=benchmark_l2,
        max_abs_error=float(np.max(np.abs(error))),
        mean_abs_error=float(np.mean(np.abs(error))),
        rms_error=float(np.sqrt(np.mean(error**2))),
    )


def compute_error_series(
    h5_path: Path,
    benchmark_h5_path: Path,
    dataset_or_group: str,
    column: int | None,
    axis: str,
    time_dataset: str | None,
) -> list[ErrorMetrics]:
    series_paths = common_series_datasets(h5_path, benchmark_h5_path, dataset_or_group)
    time_values = read_time_values(h5_path, time_dataset)

    metrics = []
    for index, (timestep, dataset) in enumerate(series_paths):
        time = resolve_time(h5_path, dataset, timestep, index, time_values)
        metrics.append(
            compute_error(
                h5_path,
                benchmark_h5_path,
                dataset,
                column,
                axis,
                time=time,
                timestep=timestep,
            )
        )
    return metrics


def write_error_series_csv(path: Path, metrics: list[ErrorMetrics]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "t",
                "timestep",
                "dataset",
                "n_values",
                "relative_l2_error",
                "absolute_l2_error",
                "benchmark_l2_norm",
                "rms_error",
                "mean_abs_error",
                "max_abs_error",
            ]
        )
        for metric in metrics:
            writer.writerow(
                [
                    f"{metric.time:.16e}",
                    metric.timestep,
                    metric.dataset,
                    metric.count,
                    f"{metric.relative_l2:.16e}",
                    f"{metric.absolute_l2:.16e}",
                    f"{metric.benchmark_l2:.16e}",
                    f"{metric.rms_error:.16e}",
                    f"{metric.mean_abs_error:.16e}",
                    f"{metric.max_abs_error:.16e}",
                ]
            )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Compute ||z_bed - z_bed_benchmark||_2 / ||z_bed_benchmark||_2 "
            "for one HDF5 file relative to a benchmark HDF5 file."
        )
    )
    parser.add_argument("h5file", type=Path, help="HDF5 file to evaluate")
    parser.add_argument("benchmark_h5file", type=Path, help="Benchmark HDF5 file")
    parser.add_argument(
        "--dataset",
        default=None,
        help=(
            "HDF5 dataset path containing bed elevation, or a group containing "
            "one child dataset per timestep. If omitted, the script tries to "
            "auto-detect a single common bed-like dataset."
        ),
    )
    parser.add_argument(
        "--column",
        type=int,
        default=None,
        help=(
            "0-based component index for multi-column datasets. For BASEHPC "
            "/NodesAll/Coordnts, use --column 2 to compare z."
        ),
    )
    parser.add_argument(
        "--column-axis",
        choices=("auto", "first", "last"),
        default="auto",
        help="Axis used by --column. Default: auto.",
    )
    parser.add_argument(
        "--list-candidates",
        action="store_true",
        help="Print common bed-like dataset candidates and exit.",
    )
    parser.add_argument(
        "--time-dataset",
        default=None,
        help=(
            "Optional HDF5 dataset containing physical time values. If omitted, "
            "the script uses each timestep dataset's time attribute when present, "
            "then falls back to the numeric timestep name or row index."
        ),
    )
    parser.add_argument(
        "--out-csv",
        type=Path,
        default=Path("bed_l2_error_series.csv"),
        help="CSV file for the t-error series. Default: bed_l2_error_series.csv.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.list_candidates:
        for candidate in common_bed_candidates(args.h5file, args.benchmark_h5file):
            print(candidate)
        return 0

    dataset = resolve_dataset(args.h5file, args.benchmark_h5file, args.dataset)
    metrics = compute_error_series(
        args.h5file,
        args.benchmark_h5file,
        dataset,
        args.column,
        args.column_axis,
        args.time_dataset,
    )
    write_error_series_csv(args.out_csv, metrics)

    first = metrics[0]
    last = metrics[-1]
    print(f"dataset_or_group: {dataset}")
    print(f"n_steps: {len(metrics)}")
    print(f"csv: {args.out_csv}")
    print(f"first_t: {first.time:.16e}")
    print(f"first_relative_l2_error: {first.relative_l2:.16e}")
    if len(metrics) > 1:
        print(f"last_t: {last.time:.16e}")
        print(f"last_relative_l2_error: {last.relative_l2:.16e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
