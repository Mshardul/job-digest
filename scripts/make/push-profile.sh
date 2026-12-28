#!/bin/sh
# Validates profile.yaml, then replaces the workflow's profile secret.
set -eu
cd "$(dirname "$0")/../.."

if [ ! -f profile.yaml ]; then
	echo "profile.yaml is missing; run make init" >&2
	exit 1
fi
repo=$(sh scripts/make/origin-repo.sh)
uv run job-digest validate-profile
sh scripts/make/confirm.sh push-profile \
	"This replaces the JOB_DIGEST_PROFILE secret on $repo; the old value cannot be read back."
gh secret set JOB_DIGEST_PROFILE --repo "$repo" <profile.yaml
