function dataCells = BMv4_BASEHPC_ReadCellResults(h5Path, dataSetName, outputTimeStepIndex)
% BMv4_BASEHPC_ReadCellResults Read cell-based result dataset(s) from HDF5.
%   dataCells = BMv4_BASEHPC_ReadCellResults(h5Path, dataSetName, outputTimeStepIndex)
%   reads dataset(s) at /RESULTS/CellsAll/<dataSetName>/<outputTimeStepIndex>.
%
%   Inputs:
%     h5Path              - path to the results HDF5 file
%     dataSetName         - name of the dataset under CellsAll (e.g., 'HydState')
%     outputTimeStepIndex - output index or indices (numeric array or string/cellstr).
%                           Numeric values are zero-padded to 7 digits per the convention.
%
%   Output:
%     dataCells - cell array of arrays returned by h5read for each requested index

% Normalize timestep strings list
if isnumeric(outputTimeStepIndex)
    idxStrs = arrayfun(@(i) sprintf('%07d', i), outputTimeStepIndex(:), 'UniformOutput', false);
elseif isstring(outputTimeStepIndex) || ischar(outputTimeStepIndex)
    idxStrs = cellstr(outputTimeStepIndex(:));
elseif iscellstr(outputTimeStepIndex)
    idxStrs = outputTimeStepIndex(:);
else
    error('outputTimeStepIndex must be numeric, string-like, or cellstr');
end

% Read each requested timestep
nt = numel(idxStrs);
dataCells = cell(nt, 1);
for k = 1:nt
    dataPath = sprintf('/RESULTS/CellsAll/%s/%s', dataSetName, idxStrs{k});
    try
        d = h5read(h5Path, dataPath);
    catch ME
        error('Failed to read dataset %s: %s', dataPath, ME.message);
    end
    if isnumeric(d)
        d = double(d);
    end
    dataCells{k} = d;
end
end