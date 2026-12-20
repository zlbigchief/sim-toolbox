"""Write a flat structured triangular flume in BASEMENT 2DM format.

Alternating diagonals and signed terminal node IDs follow regular_wave_flume.py.
Only the Python standard library is required.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path


def wave_grid(kh: float, depth: float, wavelengths: float,
              cells_per_wavelength: int) -> tuple[float, int]:
    """Return length and longitudinal cell count for a relative depth k*h."""
    if not all(math.isfinite(x) and x > 0 for x in (kh, depth, wavelengths)):
        raise ValueError("kh, depth and wavelength count must be finite and positive")
    if not isinstance(cells_per_wavelength, int) or cells_per_wavelength < 1:
        raise ValueError("cells_per_wavelength must be a positive integer")
    length = wavelengths * (2 * math.pi / (kh / depth))
    cells = round(wavelengths * cells_per_wavelength)
    if cells < 1:
        raise ValueError("The selected length and resolution give fewer than one cell")
    return length, cells


def write_mesh(
    output: Path,
    *,
    length: float,
    nx: int,
    ny: int = 1,
    width: float | None = None,
    x_origin: float = 0.0,
    y_origin: float = 0.0,
    bed: float = 0.0,
    material: int = 1,
    inflow: str = "inflow",
    outflow: str = "outflow",
) -> tuple[float, float]:
    """Write a new mesh and return (dx, dy). The origin is the lower left."""
    output = Path(output)
    if output.suffix.lower() != ".2dm":
        raise ValueError("Expected a .2dm output path")
    if not all(isinstance(n, int) and n > 0 for n in (nx, ny)):
        raise ValueError("nx and ny must be positive integers")
    if not isinstance(material, int) or material < 0:
        raise ValueError("Material ID must be a nonnegative integer")
    if inflow == outflow or any(not s or any(c.isspace() for c in s) for s in (inflow, outflow)):
        raise ValueError("Use distinct, nonempty boundary names without whitespace")
    dx = length / nx
    dy = dx if width is None else width / ny
    if not all(math.isfinite(x) for x in (x_origin, y_origin, bed, dx, dy,
                                          x_origin + length, y_origin + ny * dy)):
        raise ValueError("The domain must have finite coordinates")
    if dx <= 0 or dy <= 0:
        raise ValueError("Length and width must be positive")
    if x_origin + dx == x_origin or y_origin + dy == y_origin:
        raise ValueError("Cell size is too small for the supplied origin")

    def node(i, j):
        return 1 + i * (ny + 1) + j

    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("MESH2D\nNUM_MATERIALS_PER_ELEM 1\n")
        for i in range(nx + 1):
            x = x_origin + i * dx
            for j in range(ny + 1):
                y = y_origin + j * dy
                stream.write(f"ND {node(i,j)} {x:.17g} {y:.17g} {bed:.17g}\n")

        element = 1
        for i in range(nx):
            for j in range(ny):
                a, b = node(i, j), node(i + 1, j)
                c, d = b + 1, a + 1
                triangles = ((a, b, c), (a, c, d)) if (i+j) % 2 == 0 else ((a, b, d), (b, c, d))
                for first, second, third in triangles:
                    stream.write(f"E3T {element} {first} {second} {third} {material}\n")
                    element += 1
        for i, name in ((0, inflow), (nx, outflow)):
            ids = [node(i, j) for j in range(ny + 1)]
            ids[-1] = -ids[-1]
            stream.write("NS " + " ".join(map(str, ids)) + " " + name + "\n")
    return dx, dy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--length", type=float, help="physical flume length, requires --nx")
    mode.add_argument("--kh", type=float, help="relative wave depth, requires --depth")
    parser.add_argument("--nx", type=int, help="longitudinal cell count")
    parser.add_argument("--depth", type=float, help="still-water depth in wave mode")
    parser.add_argument("--wavelengths", type=float, help="wave mode default 20")
    parser.add_argument("--cells-per-wavelength", type=int, help="wave mode default 100")
    parser.add_argument("--ny", type=int, default=1, help="transverse cell count")
    parser.add_argument("--width", type=float, help="defaults to ny times dx")
    parser.add_argument("--x-origin", type=float, default=0.)
    parser.add_argument("--y-origin", type=float, default=0.)
    parser.add_argument("--bed", type=float, default=0.)
    parser.add_argument("--material", type=int, default=1)
    parser.add_argument("--inflow", default="inflow")
    parser.add_argument("--outflow", default="outflow")
    args = parser.parse_args()
    try:
        if args.kh is not None:
            if args.depth is None or args.nx is not None:
                parser.error("Use --depth with --kh and omit --nx")
            length, nx = wave_grid(
                args.kh, args.depth, 20. if args.wavelengths is None else args.wavelengths,
                100 if args.cells_per_wavelength is None else args.cells_per_wavelength,
            )
        else:
            if args.nx is None or any(v is not None for v in
                                      (args.depth, args.wavelengths, args.cells_per_wavelength)):
                parser.error("Use --nx with --length and omit wave options")
            length, nx = args.length, args.nx
        dx, dy = write_mesh(
            args.output, length=length, nx=nx, ny=args.ny, width=args.width,
            x_origin=args.x_origin, y_origin=args.y_origin, bed=args.bed,
            material=args.material, inflow=args.inflow, outflow=args.outflow,
        )
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))
    print(f"Saved {args.output} with {2 * nx * args.ny} triangles, dx={dx:g}, dy={dy:g}")


if __name__ == "__main__":
    main()
