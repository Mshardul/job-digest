"""Stable fingerprint of the job fields that affect gates and scoring."""

from __future__ import annotations

import hashlib
import json

from job_digest.models.job import Job

# Raise when matching rules change, so stored jobs are scored again.
MATCHING_VERSION = 3


def job_fingerprint(job: Job) -> str:
    payload = {
        "matching": MATCHING_VERSION,
        "title": job.title,
        "company": job.company,
        "regions": job.regions,
        "description": job.description,
        "tags": job.tags,
        "pay_min": job.pay_min,
        "pay_max": job.pay_max,
        "currency": job.currency,
        "pay_period": job.pay_period,
        "posted_at": job.posted_at.isoformat(),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
