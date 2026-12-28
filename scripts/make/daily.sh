#!/bin/sh
# Validate, confirm, fetch and send. A partial fetch still sends, then fails.
set -eu
cd "$(dirname "$0")/../.."

uv run job-digest validate-profile
sh scripts/make/confirm.sh daily "This fetches jobs and sends real email."
fetch_status=0
uv run job-digest fetch --enabled || fetch_status=$?
send_status=0
uv run job-digest send || send_status=$?
if [ "$fetch_status" -ne 0 ]; then exit "$fetch_status"; fi
exit "$send_status"
