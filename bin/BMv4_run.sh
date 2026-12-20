#!/usr/bin/env bash
set -euo pipefail

LOG_FILE="BMv4_run.log"
# keep a handle to the original stdout for final messaging
exec 3>&1
# send all script output to the log only (truncate to start fresh)
exec >"$LOG_FILE" 2>&1
echo "==== $(date -Is) ===="

CASE_DIR="$(basename "$(pwd -P)")"
CASE_NAME="${CASE_DIR%%_*}"
if [[ -z "${CASE_NAME}" ]]; then
  CASE_NAME="${CASE_DIR}"
fi

RUN_H5="${CASE_NAME}_run.h5"
RESULTS_H5="${CASE_NAME}_results.h5"
RESULTS_XDMF="${CASE_NAME}_results.xdmf"

export BM_HOME=~/Dev/basement/bin/Linux
echo "Executing basement from ${BM_HOME}"
echo "Case directory: ${CASE_DIR}"
echo "Case name: ${CASE_NAME}"
echo "Run H5: ${RUN_H5}"
echo "Results H5: ${RESULTS_H5}"

"$BM_HOME/BMv4_setup" -o "${RUN_H5}" model.json
"$BM_HOME/BMv4_simulation" -b omp -n 20 -o "${RESULTS_H5}" simulation.json "${RUN_H5}"
"$BM_HOME/BMv4_results" -o "${RESULTS_XDMF}" results.json "${RESULTS_H5}"

echo "==== finished at $(date -Is) ===="
echo "Simulation finished. Log: ${LOG_FILE}" >&3