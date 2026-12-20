#!/usr/bin/env python3
import argparse
from pathlib import Path
import h5py
import numpy as np

DEFAULT_DSET = "/RESULTS/CellsAll/HydState/0000010"

def dataset_to_outname(dataset_path: str) -> str:
    # /RESULTS/CellsAll/HydState/0000010 -> RESULTS_CellsAll_HydState_0000010.dat
    parts = [p for p in dataset_path.strip("/").split("/") if p]
    return "_".join(parts) + ".dat"

def main():
    p = argparse.ArgumentParser()
    p.add_argument("h5file")
    p.add_argument("--dataset", default=DEFAULT_DSET)
    p.add_argument("--out", default=None, help="Output file; if omitted, derived from dataset path")
    p.add_argument("--decimals", type=int, default=12)
    args = p.parse_args()

    out_file = args.out if args.out else dataset_to_outname(args.dataset)

    with h5py.File(args.h5file, "r") as f:
        if args.dataset not in f:
            raise KeyError(f"Dataset not found: {args.dataset}")
        data = np.asarray(f[args.dataset][()])

    if data.ndim != 2 or data.shape[1] != 3:
        raise ValueError(f"Expected shape (N,3), got {data.shape}")

    widths = []
    for j in range(3):
        col = data[:, j]
        max_abs = np.nanmax(np.abs(col)) if col.size else 0.0
        int_digits = len(str(int(max_abs))) if max_abs >= 1 else 1
        widths.append(1 + int_digits + 1 + args.decimals)  # sign + int + dot + frac

    with open(out_file, "w") as w:
        for row in data:
            w.write(" ".join(f"{v:{widths[j]}.{args.decimals}f}" for j, v in enumerate(row)) + "\n")

    print(f"Saved {data.shape[0]}x{data.shape[1]} to {out_file}")

if __name__ == "__main__":
    main()

