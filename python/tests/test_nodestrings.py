"""Regression tests using tiny in-memory examples and disposable local files."""
import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import nodestrings as ns


# Two quads. IDs intentionally disagree with geometric order.
GRID = (b"MESH2D\nNUM_MATERIALS_PER_ELEM 1\n"
        b"ND 7 1 0 0\nND 1 0 0 -1\nND 2 2 0 0\n"
        b"ND 4 0 1 1\nND 5 1 1 0\nND 6 2 1 0\n"
        b"E4Q 1 1 7 5 4 1\nE4Q 2 7 2 6 5 1\n")
INLET = b"NS 1 -4 inflow\n"
RIGHT = dict(name="right", polyline=[[2, 1], [2, 0]], tol=0)


class NodeStringsTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(work.cleanup)
        self.source = Path(work.name) / "input.2dm"
        self.dest = Path(work.name) / "output.2dm"

    def mesh(self, data=GRID + INLET):
        self.source.write_bytes(data)
        return ns.read_2dm(self.source)

    def cli(self, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            ns.main([str(a) for a in args])
        return output.getvalue()

    def test_terminal_id_and_first_node(self):
        mesh = self.mesh()
        self.assertEqual(mesh.strings, [ns.NodeString("inflow", (1, 4))])
        self.assertTrue(ns.validate(mesh, exterior=True))
        self.assertIn("1 -> 4", self.cli("inspect", self.source, "--ids"))

    def test_continuations_and_coordinates(self):
        mesh = self.mesh(GRID + INLET + b" NS 2 7\n NS -1 bottom edge\n")
        path = self.dest.with_suffix(".csv")
        ns.export_csv(mesh, path, name="bottom edge", include_z=True)
        with path.open(newline="") as src:
            rows = list(csv.reader(src))
        self.assertEqual(rows[0], ["nodestring_name", "node_id", "x", "y", "z"])
        self.assertEqual([row[1] for row in rows[1:]], ["2", "7", "1"])
        self.assertEqual(rows[-1], ["bottom edge", "1", "0.0", "0.0", "-1.0"])

    def test_preserve_input_bytes_and_insert_before_end(self):
        original = (GRID + b"# untouched\n" + INLET + b"END\n").replace(b"\n", b"\r\n")
        mesh = self.mesh(original)
        ns.add_nodestrings(mesh, self.dest, [RIGHT])
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(self.dest.read_bytes(), original.replace(b"END", b"NS 6 -2 right\r\nEND"))
        self.assertTrue(ns.validate(ns.read_2dm(self.dest), exterior=True))

    def test_cli_bent_boundary_and_missing_final_newline(self):
        self.mesh(GRID.rstrip())
        self.cli("add", self.source, self.dest, "--name", "wall", "--tol", ".01",
                 "--point", "2", "1", "--point", "2", "0", "--point", "0", "-0.005")
        self.assertEqual(self.dest.read_bytes(), GRID + b"NS 6 2 7 -1 wall\n")
        self.cli("validate", self.dest, "--exterior")

    def test_cli_json_and_csv(self):
        self.mesh(GRID)
        config = self.source.with_suffix(".json")
        left = dict(name="left", polyline=[[0, 0], [0, 1]], tol=0)
        config.write_text(json.dumps([left, RIGHT]))
        self.cli("add", self.source, self.dest, "--boundaries", config)
        output = self.dest.with_suffix(".csv")
        self.cli("export", self.dest, output)
        self.assertEqual(output.read_text().splitlines(), [
            "nodestring_name,node_id,x,y", "left,1,0.0,0.0", "left,4,0.0,1.0",
            "right,6,2.0,1.0", "right,2,2.0,0.0",
        ])

    def test_loop(self):
        loop = [(0, 0), (2, 0), (2, 1), (0, 1), (0, 0)]
        result = ns.add_nodestrings(self.mesh(GRID), self.dest,
                                    [dict(name="all", polyline=loop, tol=0)], exterior=True)
        self.assertEqual(result[0].ids, (1, 7, 2, 6, 5, 4, 1))

    def test_interior_and_exterior(self):
        mesh = self.mesh(GRID + b"NS 7 -5 interior\n")
        self.assertTrue(ns.validate(mesh))
        with self.assertRaisesRegex(ValueError, "2 adjacent"):
            ns.validate(mesh, exterior=True)

    def test_triangle_closing_edge(self):
        mesh = self.mesh(b"MESH2D\nND 1 0 0\nND 3 1 0\nND 4 0 1\nE3T 1 1 3 4 1\n" + INLET)
        self.assertTrue(ns.validate(mesh, exterior=True))
        self.assertEqual(mesh.nodes[4], (0., 1., 0.))

    def test_without_elements(self):
        mesh = self.mesh(b"ND 1 0 0\nND 4 0 1\n" + INLET)
        self.assertFalse(ns.validate(mesh))
        with self.assertRaisesRegex(ValueError, "requires"):
            ns.validate(mesh, exterior=True)

    def test_unknown_name_and_no_records(self):
        for mesh in (self.mesh(GRID), self.mesh()):
            with self.assertRaises(ValueError):
                ns.export_csv(mesh, self.dest, name="unknown")
            self.assertFalse(self.dest.exists())

    def test_element_and_name_errors(self):
        for record in (b"E3T 7 2 6 99 1", b"E4Q 8 1 7 5 5 1", b"E3T 9 1 7"):
            with self.subTest(record=record), self.assertRaises(ValueError):
                ns.validate(self.mesh(GRID + INLET + record))

    def test_polyline_requires_xy_pairs(self):
        mesh = self.mesh()
        for bad in (None, ["00", "01"], [[False, 0], [0, 1]], [[0, 0, 1], [0, 1]]):
            with self.subTest(polyline=bad), self.assertRaises(ValueError):
                ns.select_nodes_for_polyline(mesh.nodes, bad, 0)

    def test_bad_input(self):
        for invalid in (b"NS 1 4", b"NS 1 4 name", b"NS 1 0 -4 bad", b"NS 1 -4",
                        b"NS -4 short", b"NS 1 4 -4 repeat", b"NS 1 -100 missing",
                        b"NS 1 -5 diagonal", b"ND 1 0 0", b"ND 9 nan 0", INLET + INLET):
            with self.subTest(record=invalid), self.assertRaises(ValueError):
                ns.validate(self.mesh(GRID + invalid))

    def test_invalid_or_ambiguous_geometry(self):
        mesh = self.mesh()
        for points, tol in [([], 1), ([(0, 0), (0, 0)], 1), ([(0, 0), (1, 0)], -1),
                            ([(0, 0), (1, 0)], float("nan")), ([(0, 0), (1, 0)], 1),
                            ([(0, 0), (0, 0.3)], 0), ([(0, 0), (float("inf"), 1)], 0)]:
            with self.subTest(points=points, tol=tol), self.assertRaises(ValueError):
                ns.select_nodes_for_polyline(mesh.nodes, points, tol)

    def test_bad_batch_creates_no_file(self):
        mesh = self.mesh()
        for bad in (RIGHT, dict(RIGHT, name="inflow"), dict(RIGHT, name="new\nNS"),
                    dict(RIGHT, name="skip", polyline=[[0, 0], [1, 1]]), {}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ns.add_nodestrings(mesh, self.dest, [RIGHT, bad])
            self.assertFalse(self.dest.exists())

    def test_no_overwriting_mesh_or_csv(self):
        mesh = self.mesh()
        self.dest.write_bytes(b"keep")
        for path in (self.source, self.dest):
            with self.assertRaises(FileExistsError):
                ns.add_nodestrings(mesh, path, [RIGHT])
            with self.assertRaises(FileExistsError):
                ns.export_csv(mesh, path)
        self.assertEqual(self.source.read_bytes(), GRID + INLET)
        self.assertEqual(self.dest.read_bytes(), b"keep")

    def test_invalid_cli_exits_unsuccessfully(self):
        self.mesh(GRID + b"NS 1 -99 bad")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
            self.cli("validate", self.source)
        self.assertEqual(err.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
