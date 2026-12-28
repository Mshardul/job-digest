#!/bin/sh
# Shows the latest digest run; the full log exists only once it has finished.
set -eu
cd "$(dirname "$0")/../.."

repo=$(sh scripts/make/origin-repo.sh)
latest=$(gh run list --workflow digest.yml --repo "$repo" --limit 1 \
	--json databaseId,status --jq '.[] | "\(.databaseId) \(.status)"')
if [ -z "$latest" ]; then
	echo "no digest run yet on $repo" >&2
	exit 0
fi
id=${latest%% *}
if [ "${latest#* }" = completed ]; then
	gh run view "$id" --repo "$repo" --log
else
	gh run view "$id" --repo "$repo"
fi
