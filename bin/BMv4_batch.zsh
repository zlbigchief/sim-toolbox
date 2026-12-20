#!/usr/bin/env zsh
# Run from the parent directory of the case folders.
emulate -R zsh
setopt nounset

die() {
    print -ru2 -- "BMv4_batch: $*"
    exit 1
}

if [[ ${1-} == --help || ${1-} == -h ]]; then
    print -r -- "Usage: ${0:t} [--dry-run] [A 01_SWE1 kh_0p2 ...]
With no selectors, run all visible immediate subdirectories containing
model.json, simulation.json and results.json. Exact directory names take
priority; a letter such as A also selects a unique runnable A_* case.
Cases run sequentially under nohup. Existing outputs follow BMv4_run.sh's
normal overwrite behavior. Set BMV4_RUN to override the runner path."
    exit 0
fi

dry_run=0
if [[ ${1-} == --dry-run ]]; then
    dry_run=1
    shift
fi

runner=${BMV4_RUN:-}
if [[ -z $runner ]]; then
    for candidate in "${0:A:h}/BMv4_run.sh" "${0:A:h}/../myBASEMENTUtility/Bash/BMv4_run.sh" \
                     "${commands[BMv4_run.sh]-}" "$HOME/Dev/myBASEMENTUtility/Bash/BMv4_run.sh"; do
        if [[ -f $candidate ]]; then
            runner=$candidate
            break
        fi
    done
fi
[[ -f $runner && -r $runner ]] || die "Set BMV4_RUN to a readable BMv4_run.sh."
runner=${runner:A}

has_inputs() {
    local input
    for input in model.json simulation.json results.json; do
        if [[ ! -f "$1/$input" || ! -r "$1/$input" ]]; then
            [[ ${2-} == required ]] && die "Missing or unreadable: $1/$input"
            return 1
        fi
    done
    return 0
}

typeset -aU cases
if (( $# == 0 )); then
    for dir in *(N/); do
        has_inputs "$dir" && cases+=("$dir")
    done
else
    for arg in "$@"; do
        name=${arg%/}
        name=${name#./}
        if [[ $name == [A-Za-z] && ! -d $name ]]; then
            matches=()
            for dir in ${(U)name}_*(N/); do
                has_inputs "$dir" && matches+=("$dir")
            done
            (( ${#matches} )) || die "No case for $arg in $PWD"
            (( ${#matches} == 1 )) || die "Ambiguous letter $arg. Specify a directory: ${matches[*]}"
            name=$matches[1]
        fi
        [[ $name != . && $name != .. && $name != */* && -d $name ]] || die "Unknown case: $arg"
        has_inputs "$name" required
        cases+=("$name")
    done
fi
(( ${#cases} )) || die "No runnable case directories in $PWD"

print -r -- "Runner: $runner"
print -r -- "Queue (${#cases}): ${cases[*]}"
(( dry_run )) && exit 0
for tool in nohup setsid zsh bash flock; do
    (( $+commands[$tool] )) || die "Required command not found: $tool"
done
log=$(mktemp "$PWD/BMv4_batch_$(date +%Y%m%d_%H%M%S)_XXXXXX.log") || exit 1

# setsid -f forks a worker in a new session, independent of the terminal.
nohup setsid -f zsh -fc '
    runner=$1
    shift
    failed=()
    print -r -- "Batch PID: $$"
    print -r -- "Directory: $PWD, runner: $runner"
    print -r -- "Queue: $*"
    for dir in "$@"; do
        print -r -- "[$(date -Is)] START $dir"
        if (
            cd -- "./$dir" || exit 1
            flock -n 9 || { print -u2 "Case locked by another batch: $dir"; exit 1; }
            exec bash "$runner"
        ) 9<"$dir"; then
            print -r -- "[$(date -Is)] PASS  $dir"
        else
            rc=$?
            print -r -- "[$(date -Is)] FAIL  $dir (exit $rc)"
            failed+=("$dir")
        fi
    done
    print -r -- "Finished: $(($# - ${#failed}))/$# passed"
    if (( ${#failed} )); then
        print -r -- "Failed: ${failed[*]}"
        exit 1
    fi
' BMv4_batch "$runner" "${cases[@]}" </dev/null >"$log" 2>&1 || die "Launch failed. See $log"

# Report the detached worker PID, not the short-lived setsid process.
for attempt in {1..100}; do
    if [[ -s $log ]]; then
        read -r first_line < "$log"
        [[ $first_line == 'Batch PID: '<-> ]] || die "Launch failed. See $log"
        print -r -- "$first_line"
        print -r -- "Monitor: tail -f ${(q)log}"
        exit 0
    fi
    sleep 0.02
done
die "Could not confirm batch start. Check $log before retrying."
