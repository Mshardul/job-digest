"""The one local server: it checks each request and hands it to a tab's API."""

from __future__ import annotations

from collections.abc import Mapping
from email.message import Message
from urllib.parse import urlsplit

from job_digest.local_server import (
    HTML_TYPE,
    MAX_BODY_BYTES,
    Response,
    authorize,
    error_response,
)
from job_digest.tracker.api import TrackerApi
from job_digest.web.page import build_page
from job_digest.web.tracker_source import LazyTracker
from job_digest.wingman.web.api import WingmanApi


class WebApp:
    def __init__(
        self, wingman: WingmanApi, tracker: LazyTracker, token: str, port: int
    ) -> None:
        self.token = token
        self.port = port
        self._wingman = wingman
        self._tracker = tracker

    def handle(
        self, method: str, path: str, headers: Mapping[str, str] | Message, body: bytes
    ) -> Response:
        refusal = authorize(
            method,
            path,
            headers,
            port=self.port,
            token=self.token,
            token_header="X-Job-Digest-Token",
        )
        if refusal:
            return refusal
        route = urlsplit(path).path
        if method == "GET" and route == "/":
            return 200, HTML_TYPE, build_page()
        if len(body) > MAX_BODY_BYTES:
            return error_response(413, "The request is too large (limit 5 MB).")
        if route in WingmanApi.PATHS:
            return self._wingman.api(method, route, body)
        if route in TrackerApi.PATHS:
            return self._tracker.api(method, route, body)
        return error_response(404, "not found")
