# BASEMENT 2DM mesh tools

Run these examples from `sim-toolbox/python` and choose a new output path. Both new tools refuse existing files and can also be imported without generating a mesh. Lengths, widths and cell sizes use consistent distance units. Maximum triangle areas use their square.

| Tool | Choose it for | Dependencies |
|---|---|---|
| [rectangular_mesh.py](rectangular_mesh.py) | A flat or sloped rectangle, full-width interfaces, regional material IDs, area limits and partial internal segments | The adjacent [connected_trapezoids.py](connected_trapezoids.py) and the same BASEmesh `meshtool` used by the VAWPC generators |
| [structured_flume.py](structured_flume.py) | A regular grid of rectangles split into triangles, with exact cell counts and two named end boundaries | Python standard library |
| [connected_trapezoids.py](connected_trapezoids.py) | Varying widths and piecewise-linear beds | `meshtool`. The existing generator retains its original project defaults, so specify all regional lists and a fresh output path |

## Unstructured rectangles

X is longitudinal. By default the rectangle is centered at (0, 0). `--x-origin` sets the left edge and `--y-center` sets the centerline. Full-width cuts use absolute X coordinates in increasing order. Give one shared value or one left-to-right value per region for material IDs, slopes and area limits. Bed elevation is continuous, starting at `--z-origin`.

These examples preserve the source dimensions and region intent. The new factory explicitly constrains full cross sections, including the toe of the beach. Triangle numbering, refinement and connectivity may differ from the project meshes. An internal constraint does not create a named boundary condition.

```sh
# flume.py
python3 rectangular_mesh.py flat.2dm --length 500 --width 50 --max-areas 3.75

# onemeshwidth_flume.py
python3 rectangular_mesh.py narrow.2dm --length 500 --cell-size 0.2

# basin.py
python3 rectangular_mesh.py basin.2dm --length 500 --width 500 \
  --segment -150 -50 50 --material-ids 0 --max-areas 4.33

# massmovement.py
python3 rectangular_mesh.py zones.2dm --length 10000 --width 50 \
  --cuts -122 122 --material-ids 0 1 0 --max-areas 15

# slopingbeach.py
python3 rectangular_mesh.py beach.2dm --length 30 --width 1 --x-origin -0.15 \
  --cuts 0 19.85 --slopes 0 0.05037783375314861 0.05037783375314861 \
  --material-ids 0 0 1 --max-areas 0.004
```

With `--cell-size d`, width defaults to d and maximum triangle area is 0.433 d². Triangulation can add nodes across that width. Use the structured tool with `--ny 1` when the number of rows matters.

A partial segment uses `--segment X Y_MIN Y_MAX` and stays strictly inside the domain. Repeat the option at different X coordinates. Use `--cuts` when the segment must span the full width. For custom work, `rectangular_factory(...)` returns the configured factory and `write_mesh(output, length=..., width=..., max_areas=[...])` builds and saves it.

## Structured flumes

This extracts the mesh construction from `regular_wave_flume.py`. It writes `ND`, counterclockwise `E3T` elements with alternating diagonals and two `NS` records. Each nodestring ends with a negative node ID followed by its name. The origin is the lower-left corner. Width defaults to `ny * dx`. Cell counts refer to rectangular cells before splitting. The output has (nx + 1)(ny + 1) nodes and 2 nx ny triangles.

```sh
# Exactly one row across a centered flume
python3 structured_flume.py strip.2dm --length 500 --nx 2500 --ny 1 \
  --x-origin -250 --y-origin -0.1

# Wave-scaled grid from kh and still-water depth
python3 structured_flume.py wave.2dm --kh 0.2 --depth 1 \
  --wavelengths 20 --cells-per-wavelength 100 --ny 1

# Independent width and cell counts
python3 structured_flume.py channel.2dm --length 100 --width 4 --nx 200 --ny 8 \
  --material 2 --inflow upstream --outflow downstream
```

Wave mode uses wavelength 2π × depth / kh. It creates only the mesh. Boundary time series and the dispersion-case sweep stay with the original project. The library functions `wave_grid(...)` and `write_mesh(...)` return (length, nx) and (dx, dy), respectively.

The source scripts in `myBASEMENTUtility_vawpc/myBASEMENTUtility/Python` remain unchanged. The new files are parameterized adaptations. Only static checks were performed on the mesh tools. Neither a local meshtool installation nor a generated 2DM has been tested.
