#!/bin/sh
# Lists the targets of a Makefile from its "##@ group" and "target: ## text" lines.
set -eu

echo "Usage: make <target> [NAME=value]"
awk '
	/^##@ / { printf "\n%s\n", substr($0, 5); next }
	/^[a-zA-Z0-9_-]+:.*## / {
		name = $0; sub(/:.*/, "", name)
		text = $0; sub(/^.*## /, "", text)
		printf "  %-16s%s\n", name, text
	}
' "$1"
