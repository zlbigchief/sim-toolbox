#!/usr/bin/env python3
"""Generate a 2DM mesh for a chain of connected trapezoidal areas.

The domain contains ``N`` trapezoids arranged from left to right.  The
cross-section widths ``w_0, ..., w_N`` are measured in the y direction,
while the area lengths ``h_0, ..., h_(N-1)`` are measured in the x
direction.  Every cross-section is centred on ``y_center``.

The bed is constant in y.  In area i its x-gradient is ``s_i = dz/dx``.
Consequently, a bed that drops from left to right uses a negative slope.
Elevation is continuous between adjacent areas.

Edit the ``USER PARAMETERS`` block below and run:

    python connected_trapezoids.py

The command-line options may still be used to override those parameters.
"""

from __future__ import annotations

import argparse
from bisect import bisect_right
from math import isfinite
from pathlib import Path
from typing import Sequence

from meshtool import BasicFactory, Node, RegionMarker, Segment


# =============================================================================
# USER PARAMETERS
# =============================================================================

# N+1 cross-section widths in the y direction: w_0, ..., w_N.
WIDTHS = [0.294, 0.294, 0.15, 0.15, 0.234, 0.234, 0.294, 0.294]

# N trapezoid lengths in the x direction: h_0, ..., h_(N-1).
HEIGHTS = [3, 0.5, 0.2, 0.375, 0.5, 0.25, 3]

# N bed gradients dz/dx: s_0, ..., s_(N-1).
# Use negative values for a bed that drops from left to right.
SLOPES = [0, 0.4, 0, -0.4, 0, -0.2, 0]

# Maximum triangle area in every region. This can be one shared number or a
# list of N values.
# MAX_AREAS = [1.47e-4, 4.33e-5, 4.33e-5, 4.33e-5, 4.33e-5, 4.33e-5, 1.47e-4] // same as in the paper
MAX_AREAS = [5e-5, 2.33e-5, 2.33e-5, 2.33e-5, 2.33e-5, 2.33e-5, 5e-5] 

# Optional N material IDs. Use None to assign 0, 1, ..., N-1 automatically.
MATERIAL_IDS = [0, 1, 1, 1, 1, 1, 0]

# Coordinates and elevation of the centre of the left cross-section.
X_ORIGIN = -3.0
Y_CENTER = 0.0
Z_ORIGIN = 0.0

# Triangulation quality and output file.
MIN_ANGLE = 28.0
OUTPUT_FILE = Path("contraction_expansion_flume_refined_v2.2dm")


class ConnectedTrapezoidsFactory(BasicFactory):
    """BASEmesh factory for consecutive, symmetric trapezoidal areas."""

    def __init__(
        self,
        widths: Sequence[float],
        heights: Sequence[float],
        slopes: Sequence[float],
        max_areas: Sequence[float],
        *,
        material_ids: Sequence[int] | None = None,
        x_origin: float = 0.0,
        y_center: float = 0.0,
        z_origin: float = 0.0,
    ) -> None:
        super().__init__()

        self.widths = tuple(float(value) for value in widths)
        self.heights = tuple(float(value) for value in heights)
        self.slopes = tuple(float(value) for value in slopes)
        self.max_areas = tuple(float(value) for value in max_areas)
        self.n_areas = len(self.heights)

        self._validate_inputs(material_ids)
        if material_ids is None:
            self.material_ids = tuple(range(self.n_areas))
        else:
            self.material_ids = tuple(int(value) for value in material_ids)

        self.x_origin = float(x_origin)
        self.y_center = float(y_center)
        self.z_origin = float(z_origin)
        if not all(isfinite(value) for value in
                   (self.x_origin, self.y_center, self.z_origin)):
            raise ValueError("x_origin, y_center, and z_origin must be finite")

        self.x_sections = self._calculate_x_sections()
        self.z_sections = self._calculate_z_sections()
        self._create_geometry()
        self._create_region_markers()

    def _validate_inputs(self, material_ids: Sequence[int] | None) -> None:
        if self.n_areas < 1:
            raise ValueError("At least one trapezoidal area is required")
        if len(self.widths) != self.n_areas + 1:
            raise ValueError(
                "widths must contain N+1 values, where N=len(heights)"
            )
        if len(self.slopes) != self.n_areas:
            raise ValueError("slopes must contain N values")
        if len(self.max_areas) != self.n_areas:
            raise ValueError("max_areas must contain one value per area")
        if material_ids is not None and len(material_ids) != self.n_areas:
            raise ValueError("material_ids must contain one value per area")

        if not all(isfinite(value) and value > 0.0 for value in self.widths):
            raise ValueError("All widths must be finite and greater than zero")
        if not all(isfinite(value) and value > 0.0 for value in self.heights):
            raise ValueError("All heights must be finite and greater than zero")
        if not all(isfinite(value) for value in self.slopes):
            raise ValueError("All slopes must be finite")
        if not all(isfinite(value) and value > 0.0
                   for value in self.max_areas):
            raise ValueError("All maximum element areas must be positive")

    def _calculate_x_sections(self) -> tuple[float, ...]:
        positions = [self.x_origin]
        for height in self.heights:
            positions.append(positions[-1] + height)
        return tuple(positions)

    def _calculate_z_sections(self) -> tuple[float, ...]:
        elevations = [self.z_origin]
        for height, slope in zip(self.heights, self.slopes):
            elevations.append(elevations[-1] + slope * height)
        return tuple(elevations)

    def _create_geometry(self) -> None:
        lower_nodes = [
            Node((x, self.y_center - width / 2.0))
            for x, width in zip(self.x_sections, self.widths)
        ]
        upper_nodes = [
            Node((x, self.y_center + width / 2.0))
            for x, width in zip(self.x_sections, self.widths)
        ]

        # Counter-clockwise perimeter: lower-left to lower-right, then back
        # along the upper edge from upper-right to upper-left.
        perimeter = lower_nodes + list(reversed(upper_nodes))
        self.nodes = perimeter
        self.segments = [
            Segment(perimeter[index], perimeter[(index + 1) % len(perimeter)])
            for index in range(len(perimeter))
        ]

        # Constrain every internal cross-section so Triangle preserves the
        # interface and region attributes do not spread into adjacent areas.
        for index in range(1, self.n_areas):
            self.segments.append(Segment(lower_nodes[index], upper_nodes[index]))

    def _create_region_markers(self) -> None:
        self.regions = []
        for index in range(self.n_areas):
            marker_x = (
                self.x_sections[index] + self.x_sections[index + 1]
            ) / 2.0
            self.regions.append(
                RegionMarker(
                    marker_x,
                    self.y_center,
                    max_area=self.max_areas[index],
                    attribute=self.material_ids[index],
                )
            )

    def elevation_at(self, point: tuple[float, float]) -> float:
        """Return the continuous, piecewise-linear bed elevation."""
        x, _ = point
        area = bisect_right(self.x_sections, x) - 1
        area = max(0, min(area, self.n_areas - 1))
        return (
            self.z_sections[area]
            + self.slopes[area] * (x - self.x_sections[area])
        )


def generate_mesh(
    output: str | Path,
    widths: Sequence[float],
    heights: Sequence[float],
    slopes: Sequence[float],
    max_areas: Sequence[float] | float,
    *,
    material_ids: Sequence[int] | None = None,
    x_origin: float = 0.0,
    y_center: float = 0.0,
    z_origin: float = 0.0,
    min_angle: float = 28.0,
) -> None:
    """Build and save a connected-trapezoid mesh as a 2DM file."""
    n_areas = len(heights)
    if isinstance(max_areas, (int, float)):
        area_limits = [float(max_areas)] * n_areas
    else:
        area_limits = list(max_areas)

    factory = ConnectedTrapezoidsFactory(
        widths,
        heights,
        slopes,
        area_limits,
        material_ids=material_ids,
        x_origin=x_origin,
        y_center=y_center,
        z_origin=z_origin,
    )
    mesh, _ = factory.build(min_angle=min_angle)
    mesh.save(output)

    print(f"Saved {output}")
    print(f"  areas: {factory.n_areas}")
    print(f"  nodes: {len(mesh.nodes)}")
    print(f"  elements: {len(mesh.elements)}")


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--widths",
        type=float,
        nargs="+",
        metavar="W",
        help="override WIDTHS with N+1 cross-section widths",
    )
    parser.add_argument(
        "--heights",
        type=float,
        nargs="+",
        metavar="H",
        help="override HEIGHTS with N area lengths",
    )
    parser.add_argument(
        "--slopes",
        type=float,
        nargs="+",
        metavar="S",
        help="override SLOPES with N bed gradients dz/dx",
    )
    parser.add_argument(
        "--max-areas",
        type=float,
        nargs="+",
        metavar="A",
        help="override MAX_AREAS with one shared value or N values",
    )
    parser.add_argument(
        "--material-ids",
        type=int,
        nargs="+",
        metavar="ID",
        help="override MATERIAL_IDS with N material IDs",
    )
    parser.add_argument("--x-origin", type=float)
    parser.add_argument("--y-center", type=float)
    parser.add_argument("--z-origin", type=float)
    parser.add_argument("--min-angle", type=float)
    parser.add_argument(
        "--output",
        type=Path,
        help="override OUTPUT_FILE",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_arguments()
    if args.max_areas is None:
        max_areas: Sequence[float] | float = MAX_AREAS
    elif len(args.max_areas) == 1:
        max_areas = args.max_areas[0]
    else:
        max_areas = args.max_areas

    generate_mesh(
        args.output if args.output is not None else OUTPUT_FILE,
        args.widths if args.widths is not None else WIDTHS,
        args.heights if args.heights is not None else HEIGHTS,
        args.slopes if args.slopes is not None else SLOPES,
        max_areas,
        material_ids=(
            args.material_ids
            if args.material_ids is not None
            else MATERIAL_IDS
        ),
        x_origin=args.x_origin if args.x_origin is not None else X_ORIGIN,
        y_center=args.y_center if args.y_center is not None else Y_CENTER,
        z_origin=args.z_origin if args.z_origin is not None else Z_ORIGIN,
        min_angle=args.min_angle if args.min_angle is not None else MIN_ANGLE,
    )


if __name__ == "__main__":
    main()
