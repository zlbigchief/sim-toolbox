# BASEMENT views for ParaView 6.0.1

The eight PVSM files in this directory are independent templates. The original project states remain one level up. All templates were built with ParaView 6.0.1. They contain no project paths, solver labels or external script references.

## Open a template

1. Save any open work, then use **File → Load State**. Start with [solitary.pvsm](solitary.pvsm) for a self-contained example.
2. For other templates select **Choose File Names** and map each slot to a BASEMENT XDMF file. The XDMF must still be able to find its HDF5 data. See the [6.0.1 state loading guide](https://docs.paraview.org/en/v6.0.1/UsersGuide/savingResults.html#save-load-state-files-in-paraview).
3. Use **Reset Camera** on maps and rescale the surface color range to your data. Check the time controls. For the elevation view choose an actual saved reference step on **Reference time**, then move to another step. Its initial zero change is intentional.
4. For sections select each **… section** filter and set its plane origin inside the mesh. The longitudinal templates plot X at Y = 0. The difference template plots Y at X = 0. Use the builder below to set all planes together or to handle different numbers of segments. Save the result under a new name.

| Template | XDMF slots | Required cell fields | Result |
|---|---|---|---|
| [elevation.pvsm](elevation.pvsm) | case | water_surface | Current surface minus the fixed reference surface, initially at 0 s, with a time label and ±1 m color range |
| [maps.pvsm](maps.pvsm) | case_a through case_d | water_surface | Four linked plan views with a shared scale |
| [profiles.pvsm](profiles.pvsm) | case_a and case_b | water_surface, water_depth | Two overlaid section charts. Meshes can differ |
| [differences.pvsm](differences.pvsm) | case, reference | water_depth, flow_velocity vector | Two signed relative maps, transverse depth and X velocity charts and four difference arrays |
| [gn.pvsm](gn.pvsm) | case | water_surface, bottom_elevation, water_depth, gn_p | Bed and surface, gradient-based pressure and hydrostatic pressure |
| [wnh.pvsm](wnh.pvsm) | case | water_surface, bottom_elevation, water_depth, wnh_dp, flow_velocity vector | Bed and surface, pressure, X pressure flux gradient, bed source and specific discharge |
| [solitary.pvsm](solitary.pvsm) | none | none | Analytical H, dBx, dp and dw over time, initially 0–10 s |
| [waves.pvsm](waves.pvsm) | case_a and case_b | water_surface, wnh_dBx, wnh_dp, wnh_dw | Four numerical profiles overlaid with the analytical traveling wave |

### Interpreting the results

- **Time and grids.** Align physical times before comparing simulations. The elevation calculation assumes fixed cell ordering through time. The difference filter checks the two unstructured grids for identical coordinates, cell types, connectivity, order and reported data time. It performs no resampling. Use profiles on different meshes.
- **Differences.** Input order is case minus reference. With depth h, velocity u and reference values h₀ and u₀, the arrays are `delta_depth = h − h₀`, `relative_depth = (h − h₀)/h₀`, `relative_velocity = (u − u₀)/|u₀|` and `relative_speed = (|u| − |u₀|)/|u₀|`. Ratios are fractions. Zero denominators produce NaN, shown in gray on the maps. The default ±1 range is adjustable.
- **Pressure.** Both formulations use the source states' g = 9.81 and replace invalid calculator results with zero. Check dry cells before interpreting pressure. GN retains the surface, pressure and bed gradient terms. WNH uses `pb = g h + 1.5 wnh_dp / h`. The two pressure fields have different definitions. Calculations are cell based, then interpolated to points for the cut.
- **Waves.** The wave travels along positive X. The default amplitude is 3 m, depth is 10 m and the crest starts at X = 0. Compare H to surface elevation only with a compatible vertical datum and flat bed. The original scripts used `x_shift`, so supply `--crest-x` equal to its negative. The overlay uses the first case’s bounds and time. Change settings at the top of the **Solitary wave** script or rebuild. The standalone source has an editable time grid in its request-information script.
- **Embedded code.** The two wave templates include a new NumPy/VTK implementation that produces a table. The differences template includes a NumPy/VTK filter. These use the Python environment supplied with ParaView. Other templates use standard ParaView filters.

## Build a custom state

Use [build_state.py](build_state.py) with ParaView **6.0.1** `pvpython` in a fresh process. Run from this directory and use your own filenames. The builder checks the version and requested fields and refuses an existing output path. A generated project state records the absolute paths you select. Keep it with the case.

```sh
pvpython build_state.py profiles section.pvsm \
  --case Coarse coarse/results.xdmf --case Fine fine/results.xdmf --axis y --at 4.32

pvpython build_state.py differences delta.pvsm \
  --case Trial test/results.xdmf --case Reference baseline/results.xdmf --at 1.1 --limit 0.2

pvpython build_state.py waves validation.pvsm \
  --case Run1 a/results.xdmf --case Run2 b/results.xdmf \
  --amplitude 3 --depth 10 --crest-x -330 --at 0

pvpython build_state.py maps velocity.pvsm \
  --case Run1 a/results.xdmf --case Run2 b/results.xdmf --map-field flow_velocity
```

Use the template stem as the mode. `profiles` and `waves` accept one or more uniquely labeled cases. `maps` accepts two or four. The other modes take the counts in the table. The builder selects `wnh_*` or falls back to `wd_*` per wave field. For elevation use `--reference-time` and `--limit`. For pressure use `--gravity`. For the standalone wave use `--bounds XMIN XMAX` and `--samples`. The analytical comparison requires X profiles. The plane must intersect each case.

## Source review

The source paths below are relative to the parent paraview directory. Only `WaveElevationContour.pvsm` was saved in 6.0.1. The other fourteen states were saved in 5.11.2. The templates were rebuilt with 6.0.1 proxies, independently of the original case data.

| Source PVSM | Reusable part and decision |
|---|---|
| WaveElevationContour | Fixed-time subtraction, time annotation and original color stops → elevation |
| Check_profiles | WNH gradients, pressure, slope and discharge → wnh. The case-specific warp and reference mesh stay in the original |
| Compare_resutls | GN pressure and longitudinal sections → gn |
| compare_solvers_Linecharts | Seven-reader pipeline with six plotted profiles, GN pressure and depth views → profiles, gn and maps |
| Template_Contour_LineCharts | Four readers, maps and transverse cuts → maps and configurable profiles |
| compare_MillerExp_h020 | Byte-identical to Template_Contour_LineCharts. Shared extraction |
| compare_celldatadiff | Depth and velocity differences plus transverse sections → differences |
| analyticalSolWavLineChart | Traveling wave and four theory plots → solitary |
| compare_HLLC_HLL | Four solver maps and analytical overlay → maps and waves |
| compare_HLLC_RUSA | Shared numerical/analytical comparison pattern → maps and waves. Some Rusanov labels point at HLL paths. Check before reusing labels |
| compare_flux_solver | Same HLL path and Rusanov label ambiguity. Only the comparison pattern was reused |
| compare_MachNum | Four parameter variants → maps and waves |
| compare_NormMeshSize | Three resolutions and an empty fourth view → variable-count profiles and waves |
| compare_Steepness | The three amplitude/offset pairs are (1, 385), (3, 330), (6, 308). Build one analytical reference per amplitude |
| compare_solvers | Six readers with mixed field availability → profiles for all cases, waves for cases with all four fields |

The standalone source used shift 332. Most overlays used 330. Those offsets are case choices. No original programmable source or original project state was executed. The new states were reopened in 6.0.1 using small synthetic data with a different time grid. Checks covered the available chart series, analytical arrays, differences, pressures, discharge and reference-time subtraction. Real project data and GUI rendering have not been tested.
