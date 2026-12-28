#!/bin/sh
# Prints owner/repo of origin, so gh never falls back to a fork's upstream.
set -eu
cd "$(dirname "$0")/../.."

url=$(git remote get-url origin 2>/dev/null) || {
	echo "no origin remote: cannot tell which GitHub repository to use" >&2
	exit 1
}
url=${url%/}
url=${url%.git}
repo=${url##*[:/]}
rest=${url%[:/]"$repo"}
owner=${rest##*[:/]}
echo "$owner/$repo"
