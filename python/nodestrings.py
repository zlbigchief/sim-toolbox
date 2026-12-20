"""Inspect, validate, export and add named BASEMENT 2DM nodestrings.

The first integer after NS is a node. A negative ID marks the last node.
See NODESTRINGS.md for examples or run "python3 nodestrings.py --help".
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

XY = tuple[float, float]
XYZ = tuple[float, float, float]


@dataclass(frozen=True)
class NodeString:
    name: str
    ids: tuple[int, ...]  # positive IDs in traversal order


@dataclass
class Mesh:
    nodes: dict[int, XYZ]
    strings: list[NodeString]
    raw: bytes  # preserve everything outside the new NS records byte for byte


def _read(path: Path) -> bytes:
    path = Path(path)
    if path.is_symlink():
        raise ValueError(f"Refusing symbolic link {path}")
    return path.read_bytes()


def read_2dm(path: Path) -> Mesh:
    """Read ND and NS records, including consecutive NS continuation lines."""
    raw = _read(path)
    nodes = {}
    strings = []
    pending = []
    for line_no, line in enumerate(io.BytesIO(raw), 1):
        parts = line.removeprefix(b"\xef\xbb\xbf").split()
        if not parts:
            continue
        tag = parts[0]
        if pending and tag != b"NS":
            raise ValueError(f"Line {line_no}: missing negative terminal node before this record")
        if tag == b"ND":
            try:
                node = int(parts[1])
                xyz = (float(parts[2]), float(parts[3]), float(parts[4]) if len(parts) > 4 else 0.)
            except (IndexError, ValueError) as exc:
                raise ValueError(f"Line {line_no}: malformed ND record") from exc
            if node <= 0 or not all(map(math.isfinite, xyz)):
                raise ValueError(f"Line {line_no}: invalid node ID or coordinates")
            if node in nodes:
                raise ValueError(f"Line {line_no}: duplicate node {node}")
            nodes[node] = xyz
        elif tag == b"NS":
            if len(parts) == 1:
                raise ValueError(f"Line {line_no}: empty NS record")
            for i, token in enumerate(parts[1:], 1):
                try:
                    node = int(token)
                except ValueError as exc:
                    raise ValueError(f"Line {line_no}: expected node ID or negative terminator") from exc
                if node == 0:
                    raise ValueError(f"Line {line_no}: zero node ID")
                pending.append(abs(node))
                if node < 0:
                    name = b" ".join(parts[i + 1:]).decode("utf-8")
                    if not name:
                        raise ValueError(f"Line {line_no}: missing nodestring name")
                    strings.append(NodeString(name, tuple(pending)))
                    pending.clear()
                    break
    if pending:
        raise ValueError("Unterminated nodestring at end of file")
    if not nodes:
        raise ValueError("No ND records found")
    return Mesh(nodes, strings, raw)


def _edge(a, b):
    return (a, b) if a < b else (b, a)


def validate(mesh: Mesh, *, exterior: bool = False) -> bool:
    """Raise ValueError on an invalid chain. Return whether connectivity was checked."""
    names = set()
    counts = {}
    for string in mesh.strings:
        name, ids = string.name, string.ids
        if not name.strip() or not name.isprintable() or name in names:
            raise ValueError(f"Invalid or duplicate nodestring name {name!r}")
        names.add(name)
        if len(ids) < 2:
            raise ValueError(f"{name}: need at least two nodes")
        closed = ids[0] == ids[-1]
        unique = ids[:-1] if closed else ids
        if len(set(unique)) != len(unique) or (closed and len(unique) < 3):
            raise ValueError(f"{name}: repeated node or invalid loop")
        for node in ids:
            if node not in mesh.nodes:
                raise ValueError(f"{name}: missing node {node}")
        for a, b in zip(ids, ids[1:]):
            if mesh.nodes[a][:2] == mesh.nodes[b][:2]:
                raise ValueError(f"{name}: coincident nodes {a} and {b}")
            counts[_edge(a, b)] = 0

    # Only keep incidence counts for requested edges, even on large meshes.
    sizes = {b"E3T": 3, b"E4Q": 4}
    has_elements = False
    for line_no, line in enumerate(io.BytesIO(mesh.raw), 1):
        parts = line.split()
        if not parts or parts[0] not in sizes:
            continue
        has_elements = True
        size = sizes[parts[0]]
        try:
            vertices = [int(parts[i]) for i in range(2, 2 + size)]
        except (ValueError, IndexError) as exc:
            raise ValueError(f"Line {line_no}: malformed element") from exc
        if len(set(vertices)) != size or any(node not in mesh.nodes for node in vertices):
            raise ValueError(f"Line {line_no}: repeated or undefined element node")
        for a, b in zip(vertices, vertices[1:] + vertices[:1]):
            edge = _edge(a, b)
            if edge in counts:
                counts[edge] += 1
    if not has_elements:
        if exterior:
            raise ValueError("Exterior validation requires E3T or E4Q elements")
        return False
    for string in mesh.strings:
        for a, b in zip(string.ids, string.ids[1:]):
            n = counts[_edge(a, b)]
            if not n:
                raise ValueError(f"{string.name}: nodes {a} and {b} do not share a mesh edge")
            if n > 2 or (exterior and n != 1):
                raise ValueError(f"{string.name}: edge {a}-{b} has {n} adjacent elements")
    return True


def select_nodes_for_polyline(
    nodes: Mapping[int, XYZ], polyline: Sequence[XY], tol: float
) -> tuple[int, ...]:
    """Order XY matches by distance along the closest clamped segment."""
    if not isinstance(tol, (int, float)) or isinstance(tol, bool) or not math.isfinite(tol) or tol < 0:
        raise ValueError("Tolerance must be finite and nonnegative")
    if not isinstance(polyline, Sequence) or len(polyline) < 2:
        raise ValueError("A polyline needs at least two XY pairs")
    points = []
    for point in polyline:
        if (not isinstance(point, Sequence) or len(point) != 2
                or any(not isinstance(v, (int, float)) or isinstance(v, bool)
                       or not math.isfinite(v) for v in point)):
            raise ValueError("Expected a list of finite numeric XY pairs")
        points.append((float(point[0]), float(point[1])))

    segments = []
    offset = 0.
    for (x, y), (end_x, end_y) in zip(points, points[1:]):
        dx, dy = end_x - x, end_y - y
        squared = dx * dx + dy * dy
        length = math.sqrt(squared)
        if not length or not math.isfinite(length):
            raise ValueError("Zero-length or non-finite polyline segment")
        segments.append((x, y, dx, dy, squared, length, offset))
        offset += length

    xs, ys = zip(*points)
    xmin, xmax = min(xs) - tol, max(xs) + tol
    ymin, ymax = min(ys) - tol, max(ys) + tol
    selected = []
    for node, (px, py, _) in nodes.items():
        if not (xmin <= px <= xmax and ymin <= py <= ymax):
            continue
        best, along = math.inf, 0.
        for x, y, dx, dy, squared, length, start in segments:
            u, v = px - x, py - y
            fraction = (u * dx + v * dy) / squared
            t = min(1., max(0., fraction))
            distance = math.hypot(u - t * dx, v - t * dy)
            if distance < best:
                best, along = distance, start + t * length
        if best <= tol:
            selected.append((along, node))
    selected.sort()
    if len(selected) < 2:
        raise ValueError(f"Only {len(selected)} nodes matched the polyline")
    for (s, a), (t, b) in zip(selected, selected[1:]):
        if s == t:
            raise ValueError(f"Ambiguous projection of nodes {a} and {b}. Reduce tolerance.")
    ids = tuple(node for _, node in selected)
    if points[0] == points[-1]:
        if math.dist(nodes[ids[0]][:2], points[0]) > tol:
            raise ValueError("Start a closed polyline at a matching mesh node")
        ids += (ids[0],)
    return ids


def add_nodestrings(
    mesh: Mesh, output: Path, boundaries: Iterable[dict], *, exterior: bool = False
) -> list[NodeString]:
    """Validate all additions together and write a new mesh, leaving the input intact."""
    additions = []
    for item in boundaries:
        if not isinstance(item, dict) or set(item) != {"name", "polyline", "tol"}:
            raise ValueError("Each boundary needs exactly name, polyline and tol")
        name = item["name"]
        if not isinstance(name, str) or not name or any(c.isspace() for c in name):
            raise ValueError("Use a nonempty, single-token boundary name")
        try:
            ids = select_nodes_for_polyline(mesh.nodes, item["polyline"], item["tol"])
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc
        additions.append(NodeString(name, ids))
    if not additions:
        raise ValueError("No boundaries supplied")
    validate(Mesh(mesh.nodes, mesh.strings + additions, mesh.raw), exterior=exterior)

    raw = mesh.raw
    first_break = raw.find(b"\n")
    newline = b"\r\n" if first_break > 0 and raw[first_break - 1] == 13 else b"\n"
    # Insert before a final END record, preserving original bytes and line endings.
    pos = len(raw)
    end = len(raw)
    while end and raw[end - 1:end].isspace():
        end -= 1
    last = raw.rfind(b"\n", 0, end) + 1
    if raw[last:end].strip() == b"END":
        pos = last
    records = []
    for string in additions:
        ids = [*string.ids[:-1], -string.ids[-1]]
        records.append(("NS " + " ".join(map(str, ids)) + " " + string.name).encode("utf-8"))
    with Path(output).open("xb") as out:
        out.write(raw[:pos])
        if pos and not raw.endswith(b"\n", 0, pos):
            out.write(newline)
        out.write(newline.join(records) + newline)
        out.write(raw[pos:])
    return additions


def _choose(mesh, name):
    if name is None:
        return mesh.strings
    matches = [s for s in mesh.strings if s.name == name]
    if not matches:
        raise ValueError(f"Unknown nodestring {name!r}")
    return matches


def export_csv(mesh: Mesh, output: Path, *, name: str | None = None, include_z: bool = False):
    """Write coordinates in traversal order, including both endpoints."""
    validate(mesh)
    strings = _choose(mesh, name)
    if not strings:
        raise ValueError("No nodestrings to export")
    coords = ["x", "y", "z"] if include_z else ["x", "y"]
    with Path(output).open("x", encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["nodestring_name", "node_id", *coords])
        for string in strings:
            for node in string.ids:
                writer.writerow([string.name, node, *mesh.nodes[node][:len(coords)]])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="show boundary names, endpoints and lengths")
    check = commands.add_parser("validate", help="check names, node IDs and mesh edges")
    export = commands.add_parser("export", help="export coordinates in chain order")
    add = commands.add_parser("add", help="write a new mesh with additional boundaries")
    for cmd in (inspect, check, export, add):
        cmd.add_argument("mesh", type=Path)
    for cmd in (export, add):
        cmd.add_argument("output", type=Path, help="new file, must not exist")
    for cmd in (check, add):
        cmd.add_argument("--exterior", action="store_true", help="require one element per edge")
    for cmd in (inspect, export):
        cmd.add_argument("--name", help="select one named nodestring")
    inspect.add_argument("--ids", action="store_true", help="show all node IDs in order")
    export.add_argument("--include-z", action="store_true", help="append a z column")
    group = add.add_mutually_exclusive_group(required=True)
    group.add_argument("--boundaries", type=Path, help="JSON list of {name, polyline, tol} objects")
    group.add_argument("--name", help="name for a single new nodestring")
    add.add_argument("--point", type=float, nargs=2, action="append", metavar=("X", "Y"),
                     help="repeat for each vertex in order")
    add.add_argument("--tol", type=float, help="maximum XY distance in mesh units")
    args = parser.parse_args(argv)

    try:
        mesh = read_2dm(args.mesh)
        if args.command == "inspect":
            strings = _choose(mesh, args.name)
            print(f"{len(mesh.nodes)} nodes, {len(mesh.strings)} nodestrings")
            for string in strings:
                ids = string.ids
                if any(n not in mesh.nodes for n in ids):
                    raise ValueError(f"{string.name}: missing node, run validate for details")
                length = math.fsum(math.dist(mesh.nodes[a][:2], mesh.nodes[b][:2])
                                   for a, b in zip(ids, ids[1:]))
                print(f"{string.name}  {len(ids)} nodes  {ids[0]} -> {ids[-1]}  XY length {length:g}")
                if args.ids:
                    print("  " + " ".join(map(str, ids)))
        elif args.command == "validate":
            checked = validate(mesh, exterior=args.exterior)
            status = "mesh edges checked" if checked else "no E3T/E4Q connectivity to check"
            print(f"Valid: {len(mesh.strings)} nodestrings ({status})")
        elif args.command == "export":
            export_csv(mesh, args.output, name=args.name, include_z=args.include_z)
            print(f"Saved {args.output}")
        else:
            if args.boundaries is not None:
                if args.point or args.tol is not None:
                    parser.error("Supply points and tolerances in the JSON file")
                boundaries = json.loads(_read(args.boundaries))
                if not isinstance(boundaries, list):
                    parser.error("Expected a JSON list of boundaries")
            else:
                if not args.point or len(args.point) < 2 or args.tol is None:
                    parser.error("Supply --tol and at least two --point X Y options")
                boundaries = [dict(name=args.name, polyline=args.point, tol=args.tol)]
            added = add_nodestrings(mesh, args.output, boundaries, exterior=args.exterior)
            for string in added:
                print(f"Added {string.name} ({len(string.ids)} nodes) to {args.output}")
    except (ValueError, OSError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
