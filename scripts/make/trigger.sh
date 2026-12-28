#!/bin/sh
# Starts the digest workflow on GitHub.
set -eu
cd "$(dirname "$0")/../.."

repo=$(sh scripts/make/origin-repo.sh)
sh scripts/make/confirm.sh trigger "This runs the digest on $repo and sends real email."
gh workflow run digest.yml --repo "$repo"
