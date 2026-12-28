#!/bin/sh
# Creates the private local files from the examples. Never overwrites.
set -eu
cd "$(dirname "$0")/../.."
umask 077

create() {
	if [ -e "$2" ] || [ -L "$2" ]; then
		echo "$2 already exists, left as is"
		return
	fi
	if [ ! -f "$1" ]; then
		echo "$1 is missing" >&2
		exit 1
	fi
	cat "$1" >"$2"
	echo "$2 created from $1, now edit it"
}

create .env.example .env
create profile.example.yaml profile.yaml
