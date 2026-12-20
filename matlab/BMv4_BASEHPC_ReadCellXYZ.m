function [cellCenters, cellsCoords, nodes, topo] = BMv4_BASEHPC_ReadCellXYZ(h5Path, nodesPath, topoPath, indexBase)
% BMv4_BASEHPC_ReadCellXYZ Read node coords and triangle topology from HDF5.
%   [cellCenters, cellsCoords, nodes, topo] = BMv4_BASEHPC_ReadCellXYZ(h5Path)
%   reads datasets "/NodesAll/Coordnts" and "/CellsAll/Topology" by default.
%   Optional args: nodesPath, topoPath, indexBase (0,1, or empty for auto).
%
%   Returns:
%     cellCenters - Ncells x 3 array of cell center (x,y,z) from node means
%     cellsCoords - Ncells x 3 x 3 array, for each cell the 3 node (x,y,z) rows
%     nodes       - Nnodes x 3 array of node coordinates (double)
%     topo        - Ncells x 3 array of 1-based node indices (MATLAB indexing)

if nargin < 2 || isempty(nodesPath), nodesPath = '/NodesAll/Coordnts'; end
if nargin < 3 || isempty(topoPath), topoPath = '/CellsAll/Topology'; end
if nargin < 4, indexBase = []; end

% Read datasets
try
    nodes = h5read(h5Path, nodesPath);
catch ME
    error('Failed to read nodes dataset %s: %s', nodesPath, ME.message);
end
try
    topo = h5read(h5Path, topoPath);
catch ME
    error('Failed to read topology dataset %s: %s', topoPath, ME.message);
end

% Normalize nodes to Nnodes x 3 (double)
if ndims(nodes) ~= 2
    error('Nodes dataset must be 2D, got size %s', mat2str(size(nodes)));
end
[s1,s2] = size(nodes);
if s2 == 3
    nodes = double(nodes);
elseif s1 == 3
    nodes = double(nodes');
else
    error('Nodes dataset must have one dimension of size 3, got %s', mat2str(size(nodes)));
end

% Normalize topology to Ncells x 3 (numeric)
if isvector(topo)
    topo = topo(:); % column vector
    if mod(numel(topo),3) ~= 0
        error('Flat topology length is not a multiple of 3');
    end
    % reshape groups of 3 into rows: [n1 n2 n3; n4 n5 n6; ...]
    topo = reshape(topo, 3, []).';
elseif ndims(topo) == 2
    [t1,t2] = size(topo);
    if t2 == 3
        topo = topo;
    elseif t1 == 3
        topo = topo.';
    else
        error('Topology dataset must have one dimension of size 3, got %s', mat2str(size(topo)));
    end
else
    error('Topology dataset must be 1D or 2D, got ndims=%d', ndims(topo));
end

% Ensure numeric/integer-like
if ~isnumeric(topo)
    error('Topology dataset must be numeric');
end
if any(floor(topo(:)) ~= topo(:))
    error('Topology indices must be integral values');
end
topo = double(topo);  % use double for MATLAB indexing checks

% Determine index base if not provided
if isempty(indexBase)
    minIdx = min(topo(:));
    if minIdx == 0
        indexBase = 0;
    elseif minIdx == 1
        indexBase = 1;
    else
        indexBase = 0; % fallback
    end
end
if ~(indexBase == 0 || indexBase == 1)
    error('indexBase must be 0, 1, or empty');
end

% Convert to MATLAB 1-based indices
if indexBase == 0
    topo = topo + 1;
end

% Validate range
if min(topo(:)) < 1
    error('Topology contains indices < 1 after base adjustment');
end
if max(topo(:)) > size(nodes,1)
    error('Topology index out of range: max %d > number of nodes %d', max(topo(:)), size(nodes,1));
end

% Build cellsCoords: Ncells x 3 x 3
Ncells = size(topo,1);
cellsCoords = zeros(Ncells, 3, 3);
cellCenters = zeros(Ncells, 3);
for i = 1:Ncells
    % nodes(topo(i,:), :) is 3 x 3
    cellNodes = nodes(topo(i, :), :);
    cellsCoords(i, :, :) = cellNodes;
    cellCenters(i, :) = mean(cellNodes, 1);
end

% Return nodes as double (Nnodes x 3) and topo as 1-based indices
end
