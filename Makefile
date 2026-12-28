ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
IN_ROOT = cd "$(ROOT)" &&
JOB_DIGEST = $(IN_ROOT) uv run job-digest
SCRIPTS = $(ROOT)/scripts/make
# Values reach the shell through the environment, so text such as a job URL is
# never run as make or shell code.
unexport JOB PROFILE RUNS PORT DAYS
export ARG_JOB := $(value JOB)
export ARG_PROFILE := $(value PROFILE)
export ARG_RUNS := $(value RUNS)
export ARG_PORT := $(value PORT)
export ARG_DAYS := $(value DAYS)
PROFILE_ARG = $(if $(value PROFILE),--profile "$$ARG_PROFILE",)
RUNS_ARG = $(if $(value RUNS),--runs "$$ARG_RUNS",)
PORT_ARG = $(if $(value PORT),--port "$$ARG_PORT",)
DAYS_ARG = $(if $(value DAYS),--days "$$ARG_DAYS",)

.DEFAULT_GOAL := help

# Throwaway Postgres for tests. Same image as CI; not related to .env or Neon.
TEST_DB_CONTAINER = job-digest-test-db
TEST_DB_PORT ?= 55432
# Taken literally and passed through the environment, like the arguments above.
unexport TEST_DB_PORT
override TEST_DB_PORT := $(value TEST_DB_PORT)
export TEST_DB_PORT
TEST_DB_IMAGE = postgres:16@sha256:ecbbbb0453093dc78b6b392958709fe7a7c631c1e860f0123ef4938c2c5246ea
# Set JOB_DIGEST_TEST_POSTGRES_URL to use another server; Docker is then skipped.
ifeq ($(origin JOB_DIGEST_TEST_POSTGRES_URL),undefined)
JOB_DIGEST_TEST_POSTGRES_URL = postgresql+psycopg://jobdigest:jobdigest@localhost:$(TEST_DB_PORT)/jobdigest_test
TEST_DEPS = test-db
endif
# The default is expanded; a value you set is not, so "$" in a password survives.
override TEST_URL := $(if $(filter file,$(origin JOB_DIGEST_TEST_POSTGRES_URL)),$(JOB_DIGEST_TEST_POSTGRES_URL),$(value JOB_DIGEST_TEST_POSTGRES_URL))
export TEST_URL
unexport JOB_DIGEST_TEST_POSTGRES_URL
TEST_DB_ENV = TEST_DB_CONTAINER="$(TEST_DB_CONTAINER)" TEST_DB_IMAGE="$(TEST_DB_IMAGE)"

.PHONY: help validate fetch preview preview-fresh send daily explain funnel dupes \
	export-review feedback queries tracker wingman init doctor setup \
	push-profile trigger logs format lint typecheck check test test-fast \
	test-db test-db-stop

help:
	@sh "$(SCRIPTS)/help.sh" "$(ROOT)/Makefile"

##@ Pipeline

validate: ## Check the profile and local config
	$(JOB_DIGEST) validate-profile

fetch: ## Download listings and store them (PROFILE=id)
	$(JOB_DIGEST) fetch $(PROFILE_ARG)

preview: ## Print emails from stored jobs, send nothing (PROFILE=id)
	$(JOB_DIGEST) preview $(PROFILE_ARG)

preview-fresh: validate fetch preview ## Validate, fetch, then preview (PROFILE=id)

send: ## SENDS REAL EMAIL from stored jobs; asks first
	@sh "$(SCRIPTS)/confirm.sh" send "This sends real email." && $(JOB_DIGEST) send

daily: ## Validate, fetch, then SEND REAL EMAIL; asks first
	@sh "$(SCRIPTS)/daily.sh"

##@ Inspect

explain: ## Why a job scored or was rejected (JOB=id or url, PROFILE=id)
	@test -n "$$ARG_JOB" || { echo "usage: make explain JOB=<id or url>" >&2; exit 2; }
	$(JOB_DIGEST) explain "$$ARG_JOB" $(PROFILE_ARG)

funnel: ## Counts per stage over recent runs (RUNS=7)
	$(JOB_DIGEST) funnel $(RUNS_ARG)

dupes: ## List likely duplicate stored jobs (DAYS=30)
	$(JOB_DIGEST) dupes $(DAYS_ARG)

##@ Tuning

export-review: ## Write the review CSV for your verdicts
	$(JOB_DIGEST) export-review

feedback: ## Good and bad verdict counts (PROFILE=id)
	$(JOB_DIGEST) feedback $(PROFILE_ARG)

queries: ## Which search queries bring no good job (RUNS=7)
	$(JOB_DIGEST) queries $(RUNS_ARG)

##@ Pages

tracker: ## Local page to mark jobs and track applications (PORT=8766)
	$(JOB_DIGEST) tracker $(PORT_ARG)

wingman: ## Local page to answer application forms (PORT=8765)
	$(JOB_DIGEST) wingman-web $(PORT_ARG)

##@ Setup

init: ## Create .env and profile.yaml from the examples
	@sh "$(SCRIPTS)/init.sh"

doctor: ## Report what is installed and present
	@sh "$(SCRIPTS)/doctor.sh"

setup: ## Install dependencies and pre-commit hooks
	$(IN_ROOT) uv sync --inexact
	$(IN_ROOT) uv run pre-commit install

##@ GitHub

push-profile: ## Upload profile.yaml to the secret; asks first
	@sh "$(SCRIPTS)/push-profile.sh"

trigger: ## Start the digest workflow, which SENDS EMAIL; asks first
	@sh "$(SCRIPTS)/trigger.sh"

logs: ## Show the latest digest run
	@sh "$(SCRIPTS)/logs.sh"

##@ Code

format: ## Format the code
	$(IN_ROOT) uv run ruff format .

lint: ## Format check and lint, changes nothing
	$(IN_ROOT) uv run ruff format --check .
	$(IN_ROOT) uv run ruff check .

typecheck: ## Type check src
	$(IN_ROOT) uv run mypy src

check: lint typecheck test ## Everything to pass before a pull request
	$(IN_ROOT) uv run pre-commit run --all-files

##@ Tests

test: $(TEST_DEPS) ## All tests, with a throwaway Postgres (needs Docker)
	cd "$(ROOT)" && JOB_DIGEST_TEST_POSTGRES_URL="$$TEST_URL" uv run pytest

test-fast: ## Tests without Docker; Postgres tests are skipped
	$(IN_ROOT) env -u JOB_DIGEST_TEST_POSTGRES_URL uv run pytest

test-db: ## Start the test database
	@$(TEST_DB_ENV) sh "$(SCRIPTS)/test-db.sh" start

test-db-stop: ## Remove the test database
	@$(TEST_DB_ENV) sh "$(SCRIPTS)/test-db.sh" stop
