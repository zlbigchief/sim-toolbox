"""Build a new BASEMENT PVSM with ParaView 6.0.1 pvpython. See README.md."""
import argparse
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from paraview import servermanager as sm, simple as pv


# Scripts embedded only in freshly built states. No external imports from a case.
TIME_GRID = """import numpy as np
from vtkmodules.vtkCommonExecutionModel import vtkStreamingDemandDrivenPipeline as S
times = np.linspace(0.0, 10.0, 101)
info = self.GetExecutive().GetOutputInformation(0)
info.Set(S.TIME_STEPS(), times.tolist(), len(times))
info.Set(S.TIME_RANGE(), [times[0], times[-1]], 2)
"""

WAVE = """import numpy as np
from vtkmodules.vtkCommonExecutionModel import vtkStreamingDemandDrivenPipeline as S
from vtkmodules.vtkCommonDataModel import vtkDataObject
from vtkmodules.util.numpy_support import numpy_to_vtk

info = self.GetExecutive().GetOutputInformation(0)
t = info.Get(S.UPDATE_TIME_STEP()) if info.Has(S.UPDATE_TIME_STEP()) else 0.0
if self.GetNumberOfInputPorts() and self.GetNumberOfInputConnections(0):
    data = self.GetInputDataObject(0, 0)
    meta = data.GetInformation()
    if meta.Has(vtkDataObject.DATA_TIME_STEP()):
        t = meta.Get(vtkDataObject.DATA_TIME_STEP())
    xmin, xmax = data.GetBounds()[:2]
if h <= 0 or g <= 0 or h + amplitude <= 0 or xmax <= xmin or samples < 2:
    raise ValueError('Check depth, amplitude, gravity, x bounds and sample count')
x = np.linspace(xmin, xmax, samples)
speed = np.sqrt(g * (h + amplitude))
k = np.sqrt(0.75 * abs(amplitude) / h**3)
u = k * (x - crest_x - speed*t)
e = np.exp(-2*np.abs(u))
s = 4*e / (1+e)**2
eta = amplitude*s
H = h + eta
dp = -0.5*g*amplitude**2*s * (amplitude*s*s + h*(3*s-2)) / H
dw = speed*h*k*eta*np.tanh(u)
dBx = -2 * H**1.5 * dw / (h*speed)
table = self.GetOutputDataObject(0)
table.Initialize()
for name, values in [('x', x), ('H', H), ('dp', dp), ('dw', dw), ('dBx', dBx)]:
    col = numpy_to_vtk(values, deep=True)
    col.SetName(name)
    table.AddColumn(col)
table.GetInformation().Set(vtkDataObject.DATA_TIME_STEP(), t)
"""

# Input 0 is the case and input 1 is the reference. Reject a reordered mesh.
DIFFERENCES = """import builtins
import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy as array, numpy_to_vtk
from vtkmodules.vtkCommonDataModel import vtkDataObject

a, b = [self.GetInputDataObject(0, i) for i in (0, 1)]
out = self.GetOutputDataObject(0)
out.Initialize()
if not builtins.all(m.IsA('vtkUnstructuredGrid') for m in (a, b)):
    raise ValueError('Select two single unstructured grids')
key = vtkDataObject.DATA_TIME_STEP()
if a.GetInformation().Get(key) != b.GetInformation().Get(key):
    raise ValueError('Time mismatch between case and reference')
def geometry(m):
    c = m.GetCells()
    return (m.GetPoints().GetData(), m.GetCellTypesArray(), c.GetOffsetsArray(),
            c.GetConnectivityArray())
if builtins.any(not np.array_equal(array(x), array(y)) for x, y in zip(geometry(a), geometry(b))):
    raise ValueError('Geometry or cell ordering differs. Compare profiles instead.')
def read(name):
    values = [array(m.GetCellData().GetArray(name)).astype(float) for m in (a,b)]
    if values[0].shape != values[1].shape:
        raise ValueError('Array shape mismatch for ' + name)
    return values
def ratio(delta, baseline):
    return np.divide(delta, baseline, out=np.full_like(delta, np.nan), where=baseline!=0)
h, h0 = read('water_depth')
u, u0 = read('flow_velocity')
speed, speed0 = (np.linalg.norm(v, axis=1) for v in (u,u0))
out.ShallowCopy(a)
for name, values in [('delta_depth', h-h0),
                     ('relative_depth', ratio(h-h0, h0)),
                     ('relative_velocity', ratio(u-u0, speed0[:,None])),
                     ('relative_speed', ratio(speed-speed0, speed0))]:
    col = numpy_to_vtk(values, deep=True)
    col.SetName(name)
    out.GetCellData().AddArray(col)
"""

# Amplitude-normalized color stops from WaveElevationContour.
ELEVATION = [-1, .0564, .0564, .47, -.656816, .243, .46035, .81,
             -.403018, .356814, .745025, .954368, -.135742, .6882, .93, .91791,
             0, .899496, .944646, .768657, .176452, .957108, .833819, .508916,
             .412282, .927521, .621439, .315357, .69528, .8, .352, .16,
             1, .59, .0767, .119475]
COLORS = [(.02,.36,.62), (.84,.30,.08), (.02,.52,.42), (.60,.27,.67),
          (.66,.47,.02), (.18,.55,.76), (.72,.15,.32), (.22,.28,.35)]
FIELDS = {
    'elevation': ['water_surface'],
    'maps': ['water_surface'],
    'profiles': ['water_surface', 'water_depth'],
    'differences': ['water_depth', 'flow_velocity'],
    'gn': ['water_depth', 'water_surface', 'bottom_elevation', 'gn_p'],
    'wnh': ['water_depth', 'water_surface', 'bottom_elevation', 'wnh_dp', 'flow_velocity'],
    'waves': ['water_surface'],
    'solitary': [],
}


def read_case(label, filename, args):
    mode = args.mode
    reader = pv.XDMFReader(registrationName=label, FileNames=[filename])
    fields = [args.map_field] if mode == 'maps' else list(FIELDS[mode])
    available = reader.CellArrayStatus.Available
    if mode == 'waves':
        for field in ('dBx', 'dp', 'dw'):
            names = ['wnh_' + field, 'wd_' + field]
            fields.append(next((n for n in names if n in available), names[0]))
    missing = set(fields) - set(available)
    if missing:
        raise ValueError(f'{label} lacks cell arrays {sorted(missing)}')
    reader.CellArrayStatus = fields
    reader.UpdatePipeline()
    if not reader.GetDataInformation().GetNumberOfCells():
        raise ValueError(f'{label} contains no cells')
    if mode == 'differences':
        if reader.GetDataInformation().GetDataClassName() != 'vtkUnstructuredGrid':
            raise ValueError('Cell differences require single unstructured grids')
        if reader.CellData['flow_velocity'].GetNumberOfComponents() < 2:
            raise ValueError('Expected a velocity vector')
    return reader


def panels(title, types):
    layout = pv.CreateLayout(name=title)
    if len(types) == 1:
        slots = [0]
    elif len(types) == 2:
        layout.SplitVertical(0, .5)
        slots = [1, 2]
    else:
        layout.SplitVertical(0, .5)
        layout.SplitHorizontal(1, .5)
        layout.SplitHorizontal(2, .5)
        slots = [3, 4, 5, 6]
    views = []
    for kind, slot in zip(types, slots):
        v = pv.CreateView('RenderView' if kind == 'M' else 'XYChartView')
        pv.AssignViewToLayout(view=v, layout=layout, hint=slot)
        views.append(v)
    layout.SetSize(1440, 880)
    return views


def section(source, label, axis, location):
    points = pv.CellDatatoPointData(registrationName=label+' points', Input=source)
    cut = pv.PlotOnIntersectionCurves(registrationName=label+' section',
                                     Input=points, SliceType='Plane')
    along_x = axis == 'x'
    cut.SliceType.Normal = [0, 1, 0] if along_x else [1, 0, 0]
    cut.SliceType.Origin = [0, location, 0] if along_x else [location, 0, 0]
    cut.UpdatePipeline()
    if cut.GetDataInformation().GetNumberOfPoints() == 0:
        raise ValueError(f'{label} has an empty section. Adjust --at.')
    return cut


def chart(view, title, unit, axis, lines):
    view.ChartTitle = title
    view.BottomAxisTitle = axis.upper() + ' [m]'
    view.LeftAxisTitle = unit
    view.SortByXAxis = 1
    view.ShowLegend = 1
    view.ChartTitleFontSize, view.LegendFontSize = 15, 11
    # Group arrays from the same source into a single representation.
    groups = {}
    for index, (source, field, label) in enumerate(lines):
        groups.setdefault(source, []).append((index, field, label))
    for source, series in groups.items():
        rep = pv.Show(source, view, 'XYChartRepresentation')
        view.Update()
        theory = source.GetDataInformation().GetDataClassName() == 'vtkTable'
        rep.UseIndexForXAxis = 0
        rep.XArrayName = 'x' if theory else 'Points_' + axis.upper()
        visible, labels, colors, widths = [], [], [], []
        for index, field, label in series:
            keys = [key for key in rep.SeriesVisibility.Available
                    if key == field or key.startswith(field+' (segment_')]
            if not keys:
                raise ValueError(f'No series for {field} in {title}')
            rgb = (.12, .14, .18) if theory else COLORS[index % len(COLORS)]
            for key in keys:
                visible.append(key)
                labels.extend([key, label])
                colors.extend([key, *map(str, rgb)])
                widths.extend([key, '3' if theory else '2'])
        rep.SeriesVisibility = visible
        rep.SeriesLabel, rep.SeriesColor, rep.SeriesLineThickness = labels, colors, widths

def map_view(view, source, field, label, caption, limit=None):
    view.UseColorPaletteForBackground = 0
    view.Background = [1, 1, 1]
    view.OrientationAxesVisibility = 0
    view.CameraParallelProjection = 1
    disp = pv.Show(source, view)
    disp.Representation = 'Surface'
    pv.ColorBy(disp, ('CELLS', field))
    lut = disp.LookupTable
    if limit is not None:
        lut.ColorSpace = 'Lab'
        lut.RGBPoints = ELEVATION
        lut.RescaleTransferFunction(-limit, limit)
        lut.AutomaticRescaleRangeMode = 'Never'
    else:
        lut.ApplyPreset('Viridis (matplotlib)', False)
        lut.AutomaticRescaleRangeMode = 'Grow and update every timestep'
        disp.RescaleTransferFunctionToDataRange(True, False)
    lut.NanColor = [.53, .53, .53]
    disp.SetScalarBarVisibility(view, True)
    bar = pv.GetScalarBar(lut, view)
    bar.Title, bar.ComponentTitle = caption, ''
    bar.Orientation = 'Horizontal'
    bar.WindowLocation = 'Lower Center'
    bar.TitleColor, bar.LabelColor = [.12]*3, [.12]*3
    note = pv.AnnotateTimeFilter(registrationName=label+' time', Input=source)
    note.Format = label.replace('{','{{').replace('}','}}') + '    {time:.2f} s'
    text = pv.Show(note, view)
    text.WindowLocation, text.FontSize, text.Color = 'Upper Left Corner', 15, [.12]*3
    view.ResetCamera()


def calc(source, name, formula):
    return pv.Calculator(registrationName=name, Input=source, AttributeType='Cell Data',
                         ResultArrayName=name, Function=formula, ReplaceInvalidResults=1,
                         ReplacementValue=0., ResultArrayType='Double')


def gradient(source, field, name):
    return pv.Gradient(registrationName=name, Input=source, ScalarArray=['CELLS', field],
                       ResultArrayName=name, ContributingCellOption='Dataset Max',
                       ReplacementValueOption='NaN')


def pressure(source, args):
    g = str(args.gravity)
    data = calc(source, 'pb_hyd', g+' * water_depth')
    if args.mode == 'gn':
        data = gradient(data, 'water_surface', 'H_Gradient')
        data = gradient(data, 'gn_p', 'p_gradient')
        data = gradient(data, 'bottom_elevation', 'z_b_gradient')
        return calc(data, 'pb', '(6 * gn_p / water_depth - pb_hyd * dot(H_Gradient,z_b_gradient)'
                    ' - dot(p_gradient,z_b_gradient)) / (4 + mag(z_b_gradient)^2) + pb_hyd')
    data = gradient(data, 'bottom_elevation', 'grad_zb')
    data = calc(data, 'pb', 'pb_hyd + 1.5 * wnh_dp / water_depth')
    data = calc(data, 'bed_slope_source_x', '-pb * grad_zb_X')
    data = calc(data, 'pressure_mom_flux', '0.5 * '+g+' * water_depth^2 + wnh_dp')
    data = gradient(data, 'pressure_mom_flux', 'pressure_grad')
    return calc(data, 'qx', 'flow_velocity_X * water_depth')


def theory_source(args, source):
    parameters = (f'amplitude, h, g = {args.amplitude}, {args.depth}, {args.gravity}\n'
                  f'crest_x, samples = {args.crest_x}, {args.samples}\n'
                  f'xmin, xmax = {args.bounds[0]}, {args.bounds[1]}\n')
    if source is None:
        obj = pv.ProgrammableSource(registrationName='Solitary wave', OutputDataSetType='vtkTable')
        obj.ScriptRequestInformation = TIME_GRID
    else:
        obj = pv.ProgrammableFilter(registrationName='Solitary wave', Input=source,
                                    OutputDataSetType='vtkTable')
    obj.Script = parameters + WAVE
    obj.UpdatePipeline()
    return obj


def build(args, cases):
    if args.mode == 'solitary':
        readers = []
    else:
        readers = [read_case(name, file, args) for name, file in cases]
    labels = [name for name, file in cases]
    source = readers[0] if readers else None
    axis = args.axis or ('y' if args.mode == 'differences' else 'x')
    if args.mode == 'maps':
        views = panels('Surface comparison', 'M'*len(readers))
        for i, (view, reader, label) in enumerate(zip(views, readers, labels)):
            map_view(view, reader, args.map_field, label, args.map_field.replace('_', ' '))
            if i:
                pv.AddCameraLink(views[0], view)
    elif args.mode == 'elevation':
        times = list(source.TimestepValues)
        if not any(math.isclose(t, args.reference_time, abs_tol=1e-12) for t in times):
            raise ValueError('Choose --reference-time from the available simulation times')
        fixed = pv.ForceTime(registrationName='Reference time', Input=source,
                             ForcedTime=args.reference_time, IgnorePipelineTime=1)
        baseline = calc(fixed, 'surface_at_reference', 'water_surface')
        combined = pv.AppendAttributes(registrationName='Current and reference', Input=[source,baseline])
        eta = calc(combined, 'elevation_change', 'water_surface - surface_at_reference')
        views = panels('Elevation change', 'M')
        map_view(views[0], eta, 'elevation_change', labels[0], 'Surface change [m]', args.limit)
    elif args.mode in ('gn', 'wnh'):
        data = pressure(source, args)
        line = section(data, labels[0], axis, args.at)
        wnh = args.mode == 'wnh'
        views = panels(args.mode.upper()+' profiles', 'CCCC' if wnh else 'CC')
        chart(views[0], 'Surface and bed', 'Elevation [m]', axis,
              [(line,'water_surface','Surface'), (line,'bottom_elevation','Bed')])
        chart(views[1], 'Bed pressure', 'p / density [m²/s²]', axis,
              [(line,'pb','Total'), (line,'pb_hyd','Hydrostatic')])
        if wnh:
            chart(views[2], 'Pressure flux and slope', 'Term [m²/s²]', axis,
                  [(line,'pressure_grad_X','Flux gradient X'), (line,'bed_slope_source_x','Bed slope X')])
            chart(views[3], 'Specific discharge', 'qx [m²/s]', axis, [(line,'qx','qx')])
    else:
        cuts = [section(reader, label, axis, args.at) for reader, label in zip(readers, labels)]
        if args.mode in ('waves', 'solitary'):
            ref = theory_source(args, source)
            views = panels('Solitary wave', 'CCCC')
            for view, key, title, units in zip(views, ('H','dBx','dp','dw'),
                    ('Surface elevation', 'Characteristic gradient', 'Nonhydrostatic pressure',
                     'Vertical velocity integral'), ('H [m]', 'dBx [m^1.5]', 'dp [m³/s²]', 'dw [m²/s]')):
                lines = []
                for cut, label, reader in zip(cuts, labels, readers):
                    field = 'water_surface' if key == 'H' else next(
                        n for n in reader.CellArrayStatus if n.endswith('_'+key))
                    lines.append((cut, field, label))
                chart(view, title, units, 'x', lines+[(ref,key,'Analytical')])
        elif args.mode == 'profiles':
            views = panels('Profiles', 'CC')
            for view, field, title in zip(views, ('water_surface','water_depth'), ('Surface','Depth')):
                chart(view, title, title+' [m]', axis, [(c,field,n) for c,n in zip(cuts,labels)])
        elif args.mode == 'differences':
            if list(source.TimestepValues) != list(readers[1].TimestepValues):
                raise ValueError('The readers must have identical time steps')
            diff = pv.ProgrammableFilter(registrationName='Case minus reference', Input=readers,
                                         OutputDataSetType='vtkUnstructuredGrid', Script=DIFFERENCES)
            diff.UpdatePipeline()
            if 'delta_depth' not in diff.CellData.keys():
                raise ValueError('Cell comparison failed. Check geometry, connectivity and time.')
            views = panels('Cell differences', 'MMCC')
            for view, field, title in zip(views, ('relative_depth','relative_speed'), ('Depth','Speed')):
                map_view(view, diff, field, title, 'Relative change [1]', args.limit)
            pv.AddCameraLink(views[0], views[1])
            for view, field, title, units in zip(views[2:], ('water_depth','flow_velocity_X'),
                                                  ('Depth','Velocity X'), ('m','m/s')):
                chart(view, title, f'{title} [{units}]', axis, [(c,field,n) for c,n in zip(cuts,labels)])
    pv.GetAnimationScene().UpdateAnimationUsingDataTimeSteps()
    pv.SetActiveView(views[0])
    for view in views:
        view.Update()


def check_version():
    version = sm.vtkSMProxyManager
    if (version.GetVersionMajor(), version.GetVersionMinor(), version.GetVersionPatch()) != (6,0,1):
        raise RuntimeError('Use pvpython from ParaView 6.0.1')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=FIELDS)
    parser.add_argument('output', type=Path)
    parser.add_argument('--case', action='append', nargs=2, metavar=('LABEL','XDMF'), default=[])
    parser.add_argument('--axis', choices=('x','y'), help='horizontal chart coordinate')
    parser.add_argument('--at', type=float, default=0., help='fixed value of the other coordinate')
    parser.add_argument('--map-field', default='water_surface', help='cell field for maps')
    parser.add_argument('--reference-time', type=float, default=0.)
    parser.add_argument('--limit', type=float, default=1., help='symmetric difference color limit')
    parser.add_argument('--gravity', type=float, default=9.81)
    parser.add_argument('--amplitude', type=float, default=3.)
    parser.add_argument('--depth', type=float, default=10.)
    parser.add_argument('--crest-x', type=float, default=0., help='crest location at t=0')
    parser.add_argument('--samples', type=int, default=1000)
    parser.add_argument('--bounds', nargs=2, type=float, default=(-250.,250.))
    args = parser.parse_args()
    check_version()
    if args.output.suffix != '.pvsm' or os.path.lexists(args.output):
        parser.error('Choose a new .pvsm output filename')
    counts = {'solitary': (0,), 'maps': (2,4), 'differences': (2,)}
    sizes = counts.get(args.mode)
    n = len(args.case)
    if sizes is None and args.mode not in ('waves','profiles'):
        sizes = (1,)
    if (sizes and n not in sizes) or (sizes is None and not n):
        parser.error(f'Expected case count for {args.mode} is {sizes or "one or more"}')
    if args.axis == 'y' and args.mode in ('waves','solitary'):
        parser.error('The analytical wave travels in X')
    if not all(map(math.isfinite, [args.gravity, args.depth, args.amplitude, args.crest_x,
                                   args.at, args.limit, args.reference_time, *args.bounds])):
        parser.error('Numeric values must be finite')
    if min(args.gravity,args.limit,args.depth,args.depth+args.amplitude) <= 0 or (
            args.samples < 2 or args.bounds[1] <= args.bounds[0]):
        parser.error('Check gravity, color limit, wave parameters and bounds')
    if len(set(name for name, file in args.case)) != n:
        parser.error('Give each case a distinct label')
    cases = []
    for label, file in args.case:
        if not Path(file).is_file():
            parser.error(f'Cannot find {file}')
        cases.append((label, os.path.abspath(file)))
    build(args, cases)
    # Save alongside the destination and refuse to replace an existing file.
    with TemporaryDirectory(dir=str(args.output.parent)) as tmp:
        state = Path(tmp) / 'new.pvsm'
        pv.SaveState(str(state))
        data = state.read_bytes()
        with args.output.open('xb') as dest:
            dest.write(data)
    print(f'Saved {args.output}')


if __name__ == '__main__':
    main()
