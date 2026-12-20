"""Create a rectangular BASEMENT 2DM with optional regions and internal segments.

Coordinates use X along the flume and Y across it. See MESHES.md for examples.
"""
from __future__ import annotations

import argparse
import math
import os
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from typing import Sequence


def _per_region(name, values, count):
    """Expand a shared value or validate a left-to-right region list."""
    if len(values) == 1:
        return list(values) * count
    if len(values) != count:
        raise ValueError(f"{name} needs one shared value or {count} regional values")
    return list(values)


def rectangular_factory(
    length: float,
    width: float | None = None,
    *,
    cell_size: float | None = None,
    max_areas: Sequence[float] | None = None,
    cuts: Sequence[float] = (),
    material_ids: Sequence[int] = (1,),
    slopes: Sequence[float] = (0.0,),
    x_origin: float | None = None,
    y_center: float = 0.0,
    z_origin: float = 0.0,
    segments: Sequence[tuple[float, float, float]] = (),
):
    """Return a configured factory without building or writing a mesh.

    Cuts span the full width. A segment (x, y_min, y_max) constrains a line
    strictly inside a region without splitting that region in two.
    """
    if (cell_size is None) == (max_areas is None):
        raise ValueError("Specify either cell_size or max_areas")
    if cell_size is not None:
        if not math.isfinite(cell_size) or cell_size <= 0:
            raise ValueError("cell_size must be finite and positive")
        if width is None:
            width = cell_size
        max_areas = (0.433 * cell_size * cell_size,)
    if width is None or not all(math.isfinite(v) and v > 0 for v in (length, width)):
        raise ValueError("Length and width must be finite and positive")
    left = -length / 2 if x_origin is None else x_origin
    bounds = [left, *cuts, left + length]
    if not all(math.isfinite(v) for v in (*bounds, y_center, z_origin)):
        raise ValueError("Coordinates must be finite")
    lengths = [b - a for a, b in zip(bounds, bounds[1:])]
    if min(lengths) <= 0:
        raise ValueError("Cuts must be strictly increasing and inside the flume")
    n = len(lengths)
    areas = _per_region("max_areas", max_areas, n)
    materials = _per_region("material_ids", material_ids, n)
    gradients = _per_region("slopes", slopes, n)
    if any(not isinstance(m, int) or m < 0 for m in materials):
        raise ValueError("Material IDs must be nonnegative integers")
    bottom, top = y_center - width / 2, y_center + width / 2
    blocked = set(bounds)
    for x, low, high in segments:
        if not (left < x < bounds[-1] and bottom < low < high < top):
            raise ValueError("Partial segments must lie strictly inside the rectangle")
        if x in blocked:
            raise ValueError("Give every partial segment and full cut a distinct X")
        blocked.add(x)

    # Use the toolbox's existing piecewise-linear bed and constrained perimeter.
    from meshtool import Node, RegionMarker, Segment
    if __package__:
        from .connected_trapezoids import ConnectedTrapezoidsFactory
    else:
        from connected_trapezoids import ConnectedTrapezoidsFactory

    factory = ConnectedTrapezoidsFactory(
        widths=[width] * (n + 1), heights=lengths, slopes=gradients,
        max_areas=areas, material_ids=materials, x_origin=left,
        y_center=y_center, z_origin=z_origin,
    )
    for x, low, high in segments:
        start, end = Node((x, low)), Node((x, high))
        factory.nodes.extend((start, end))
        factory.segments.append(Segment(start, end))

    # A short constraint may cross the normal midpoint marker. Pick an
    # interior seed in the widest unobstructed X interval of each region.
    if segments:
        markers = []
        for i, (a, b) in enumerate(zip(bounds, bounds[1:])):
            xs = [a, *sorted(x for x, _, _ in segments if a < x < b), b]
            lo, hi = max(zip(xs, xs[1:]), key=lambda pair: pair[1] - pair[0])
            markers.append(RegionMarker(
                (lo + hi) / 2, y_center, max_area=areas[i], attribute=materials[i]
            ))
        factory.regions = markers
    return factory


def write_mesh(output: Path, *, min_angle: float = 28.0, **geometry) -> None:
    """Build a new 2DM without replacing an existing file."""
    output = Path(output)
    if output.suffix.lower() != ".2dm":
        raise ValueError("Expected a .2dm output path")
    if os.path.lexists(output):
        raise FileExistsError(f"Output already exists: {output}")
    if not math.isfinite(min_angle) or not 0 < min_angle < 60:
        raise ValueError("Minimum angle must be positive and below 60 degrees")
    factory = rectangular_factory(**geometry)
    mesh, _ = factory.build(min_angle=min_angle)
    with TemporaryDirectory(dir=output.parent) as work:
        staged = Path(work) / "mesh.2dm"
        mesh.save(staged)
        with staged.open("rb") as src, output.open("xb") as dest:
            copyfileobj(src, dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--length", type=float, required=True)
    parser.add_argument("--width", type=float, help="defaults to cell size when supplied")
    resolution = parser.add_mutually_exclusive_group(required=True)
    resolution.add_argument("--cell-size", type=float, help="limit triangle area to 0.433 times size squared")
    resolution.add_argument("--max-areas", type=float, nargs="+")
    parser.add_argument("--cuts", type=float, nargs="+", default=(), help="full-width boundaries at X")
    parser.add_argument("--segment", dest="segments", nargs=3, type=float, action="append",
                        default=[], metavar=("X", "Y_MIN", "Y_MAX"), help="partial internal constraint")
    parser.add_argument("--material-ids", type=int, nargs="+", default=(1,))
    parser.add_argument("--slopes", type=float, nargs="+", default=(0.,), help="bed gradients dz/dx")
    parser.add_argument("--x-origin", type=float, help="left edge, defaults to -length/2")
    parser.add_argument("--y-center", type=float, default=0.)
    parser.add_argument("--z-origin", type=float, default=0., help="bed elevation at the left edge")
    parser.add_argument("--min-angle", type=float, default=28.)
    args = parser.parse_args()
    try:
        write_mesh(**vars(args))
    except (ImportError, OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
