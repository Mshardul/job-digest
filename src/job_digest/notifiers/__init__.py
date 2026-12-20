"""Notifiers package for Job Digest."""

from job_digest.notifiers.base import Notifier
from job_digest.notifiers.registry import (
    get_all_required_env,
    get_notifier,
    get_required_env,
    list_notifiers,
    register_notifier,
)
from job_digest.notifiers.smtp import SmtpNotifier

register_notifier(
    "smtp",
    SmtpNotifier,
    {"SMTP_HOST", "SMTP_PORT", "SMTP_USERNAME", "SMTP_PASSWORD", "NOTIFY_TO"},
)

__all__ = [
    "Notifier",
    "SmtpNotifier",
    "register_notifier",
    "get_notifier",
    "list_notifiers",
    "get_required_env",
    "get_all_required_env",
]
