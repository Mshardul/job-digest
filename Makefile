ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
JOB_DIGEST = cd "$(ROOT)" && uv run job-digest

.PHONY: validate fetch preview send dry-run run

validate:
	$(JOB_DIGEST) validate-profile

fetch:
	$(JOB_DIGEST) fetch $(if $(PROFILE),--profile "$(PROFILE)",)

preview:
	$(JOB_DIGEST) preview $(if $(PROFILE),--profile "$(PROFILE)",)

send:
	$(JOB_DIGEST) send

dry-run: validate fetch preview

run: validate
	@fetch_status=0; \
	$(JOB_DIGEST) fetch --enabled || fetch_status=$$?; \
	send_status=0; \
	$(JOB_DIGEST) send || send_status=$$?; \
	if [ $$fetch_status -ne 0 ]; then exit $$fetch_status; fi; \
	exit $$send_status
