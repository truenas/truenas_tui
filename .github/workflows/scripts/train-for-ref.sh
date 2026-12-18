#!/usr/bin/env bash
#
# Print the TrueNAS train of a branch from .github/trains.json. When the branch is
# not in the file, print default_train. A copy of the script of the same name in
# truenas_pyos.
#
#   train-for-ref.sh REF
#
# REF is a branch name, for example master, stable/27 or the base branch of a pull
# request.

set -eu

resolve="$(dirname "$0")/resolve-train.py"
rc=0
entry=$("$resolve" branch "${1:-}") || rc=$?
case $rc in
  0) ;;
  3) entry=$("$resolve" default) ;;  # The branch is not in the file.
  *) exit "$rc" ;;                   # The file is not correct.
esac
jq -r '.train' <<< "$entry"
