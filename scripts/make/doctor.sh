#!/bin/sh
# Reports presence only: private files are never read and tool output is dropped.
set -eu
cd "$(dirname "$0")/../.."

failed=0
report() {
	required=$1
	item=$2
	shift 2
	if "$@" >/dev/null 2>&1; then
		echo "ok $item"
	else
		echo "missing $item"
		if [ "$required" = required ]; then failed=1; fi
	fi
}

report optional git command -v git
report required uv command -v uv
report optional docker command -v docker
report optional gh command -v gh
report optional "gh login" gh auth status
report required .env test -f .env
report required profile.yaml test -f profile.yaml
report optional private/answers.yaml test -f private/answers.yaml
exit "$failed"
