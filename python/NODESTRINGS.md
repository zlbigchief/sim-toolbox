# Named 2DM nodestrings

[nodestrings.py](nodestrings.py) uses only the Python standard library (Python 3.9+). Run the examples from `sim-toolbox/python`. It accepts meshes from the [mesh generators](MESHES.md) or other tools using the same named 2DM records. The input mesh is read only. Both mesh and CSV outputs must be new files.

## Inspect, add and check a boundary

The example uses a flume from X = −250 to 250 and Y = −1 to 1 with an existing inflow. Adjust the points and tolerance for your mesh.

```sh
python3 nodestrings.py inspect flume.2dm --ids
python3 nodestrings.py add flume.2dm tagged.2dm --name outflow \
  --point 250 -1 --point 250 1 --tol 0.001 --exterior
python3 nodestrings.py validate tagged.2dm --exterior
python3 nodestrings.py export tagged.2dm boundaries.csv
python3 nodestrings.py export tagged.2dm upstream.csv --name inflow --include-z
```

- `inspect` reports the name, node count, first and last IDs, and XY length. Pass `--name` to select one boundary and `--ids` to see the ordered node IDs.
- `add` selects existing nodes within `--tol` of the polyline in mesh XY units. Repeat `--point X Y` for bends. Ordering follows the polyline direction. Reverse the points to reverse the nodestring. Use a simple path that follows mesh edges. A repeated first point closes a loop.
- `validate` checks node IDs, names, continuity and repeated nodes. It checks adjacent pairs against triangle (`E3T`) and quadrilateral (`E4Q`) edges when available. Internal edges are allowed. `--exterior` requires every existing and new nodestring edge to border exactly one element. Without either element type only structural checks are available, and `--exterior` fails.
- `export` writes `nodestring_name,node_id,x,y` in traversal order. `--include-z` adds the elevation, defaulting to zero when absent. The first number in `NS 1 -4 inflow` is node 1. Node 4 terminates the chain. Both appear in the CSV.

Only existing nodes are selected. The tool does not move nodes, interpolate new nodes or route around gaps. A tolerance that is too large can select unintended nodes. Check the IDs and direction before assigning boundary conditions. A successful edge check alone does not establish that the chosen boundary matches your intended geometry.

## Add several boundaries together

For a fresh, untagged flume, save the following as `boundaries.json`. Use distinct single-token names. Each tolerance is independent.

```json
[
  {"name": "inflow",  "polyline": [[-250, -1], [-250, 1]], "tol": 0.001},
  {"name": "outflow", "polyline": [[250, -1], [250, 1]], "tol": 0.001}
]
```

```sh
python3 nodestrings.py add untagged.2dm tagged_both.2dm --boundaries boundaries.json --exterior
```

All boundaries are validated together before writing. Duplicate names, missing nodes, ambiguous ordering or fewer than two matched nodes cause an error. If a mesh already has `inflow`, omit that entry. Original records and line endings are preserved. New records are inserted before a final `END` if present.

The parser accepts consecutive `NS` lines through a negative terminal ID followed by a UTF-8 name. An explicit string ID before the first node, unnamed strings and higher-order element connectivity are outside this format.

## Python API

```python
from nodestrings import read_2dm, validate, add_nodestrings, export_csv

mesh = read_2dm("flume.2dm")
validate(mesh, exterior=True)
for boundary in mesh.strings:
    print(boundary.name, boundary.ids)

added = add_nodestrings(mesh, "new.2dm", [
    {"name": "outflow", "polyline": [(250, -1), (250, 1)], "tol": 0.001},
], exterior=True)
export_csv(read_2dm("new.2dm"), "outflow.csv", name="outflow")
```

`validate` raises `ValueError` on invalid input. Its return value says whether element connectivity was checked. `add_nodestrings` returns only the added strings and leaves the input object unchanged. For a selection preview, call `select_nodes_for_polyline(mesh.nodes, points, tol)` before writing.

Run the [regression tests](tests/test_nodestrings.py) with `python3 -B -m unittest discover -s tests -p 'test_nodestrings.py'`. They create disposable fixtures locally and require no simulation files.
