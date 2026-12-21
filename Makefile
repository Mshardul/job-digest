ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
JOB_DIGEST = cd "$(ROOT)" && uv run job-digest

# Throwaway Postgres for tests. Same image as CI; not related to .env or Neon.
TEST_DB_CONTAINER = job-digest-test-db
TEST_DB_PORT ?= 55432
TEST_DB_IMAGE = postgres:16@sha256:ecbbbb0453093dc78b6b392958709fe7a7c631c1e860f0123ef4938c2c5246ea
# Set JOB_DIGEST_TEST_POSTGRES_URL to use another server; Docker is then skipped.
ifeq ($(origin JOB_DIGEST_TEST_POSTGRES_URL),undefined)
JOB_DIGEST_TEST_POSTGRES_URL = postgresql+psycopg://jobdigest:jobdigest@localhost:$(TEST_DB_PORT)/jobdigest_test
TEST_DEPS = test-db
endif

.PHONY: validate fetch preview send dry-run run review test test-db test-db-stop

test: $(TEST_DEPS)
	cd "$(ROOT)" && JOB_DIGEST_TEST_POSTGRES_URL="$(JOB_DIGEST_TEST_POSTGRES_URL)" uv run pytest

test-db:
	@docker inspect $(TEST_DB_CONTAINER) >/dev/null 2>&1 || docker run -d --rm \
		--name $(TEST_DB_CONTAINER) -p 127.0.0.1:$(TEST_DB_PORT):5432 \
		-e POSTGRES_USER=jobdigest -e POSTGRES_PASSWORD=jobdigest \
		-e POSTGRES_DB=jobdigest_test $(TEST_DB_IMAGE) >/dev/null
	@for i in $$(seq 30); do \
		docker exec $(TEST_DB_CONTAINER) pg_isready -q -h 127.0.0.1 -U jobdigest && exit 0; \
		sleep 1; \
	done; echo "test database did not start" >&2; exit 1

test-db-stop:
	docker stop $(TEST_DB_CONTAINER)

validate:
	$(JOB_DIGEST) validate-profile

fetch:
	$(JOB_DIGEST) fetch $(if $(PROFILE),--profile "$(PROFILE)",)

preview:
	$(JOB_DIGEST) preview $(if $(PROFILE),--profile "$(PROFILE)",)

send:
	$(JOB_DIGEST) send

review:
	$(JOB_DIGEST) export-review

dry-run: validate fetch preview

run: validate
	@fetch_status=0; \
	$(JOB_DIGEST) fetch --enabled || fetch_status=$$?; \
	send_status=0; \
	$(JOB_DIGEST) send || send_status=$$?; \
	if [ $$fetch_status -ne 0 ]; then exit $$fetch_status; fi; \
	exit $$send_status
