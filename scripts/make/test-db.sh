#!/bin/sh
# Starts or removes the throwaway Postgres used by the tests.
set -eu

case $1 in
start)
	docker inspect "$TEST_DB_CONTAINER" >/dev/null 2>&1 || docker run -d --rm \
		--name "$TEST_DB_CONTAINER" -p "127.0.0.1:$TEST_DB_PORT:5432" \
		-e POSTGRES_USER=jobdigest -e POSTGRES_PASSWORD=jobdigest \
		-e POSTGRES_DB=jobdigest_test "$TEST_DB_IMAGE" >/dev/null
	for _ in $(seq 30); do
		docker exec "$TEST_DB_CONTAINER" pg_isready -q -h 127.0.0.1 -U jobdigest && exit 0
		sleep 1
	done
	echo "test database did not start" >&2
	exit 1
	;;
stop)
	docker stop "$TEST_DB_CONTAINER"
	;;
*)
	echo "usage: test-db.sh start|stop" >&2
	exit 2
	;;
esac
