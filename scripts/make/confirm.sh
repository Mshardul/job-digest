#!/bin/sh
# Exits 0 only when a person at a terminal types the given word.
set -eu

word=$1
message=$2

if [ ! -t 0 ]; then
	echo "$message Run it from a terminal to confirm." >&2
	exit 1
fi
printf '%s Type "%s" to continue: ' "$message" "$word" >&2
read -r answer || answer=
if [ "$answer" != "$word" ]; then
	echo "Aborted." >&2
	exit 1
fi
