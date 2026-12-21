"""Local fictional workshop-booking demo. Actor selection is not authentication."""

import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from .storage import ACTORS, BookingError, BookingStore


def unique_object(pairs):
    """Do not silently choose a different actor, slot or retry key from duplicate fields."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field.")
        result[key] = value
    return result


def create_app(database_path=None, *, clock=None, testing=False):
    app = Flask(__name__)
    app.config.update(
        TESTING=testing,
        MAX_CONTENT_LENGTH=4096,
        TRUSTED_HOSTS=["localhost", "127.0.0.1"],
    )
    store = BookingStore(
        database_path
        if database_path is not None
        else Path.cwd() / "instance" / "workshop.sqlite3",
        clock if clock is not None else lambda: datetime.now(UTC),
    )
    store.initialize()
    app.extensions["booking_store"] = store

    def error(status, code, message):
        return jsonify(error={"code": code, "message": message}), status

    @app.before_request
    def local_write_origin():
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("Origin")
            if request.headers.get("Sec-Fetch-Site") == "cross-site" or (
                origin is not None and origin != f"{request.scheme}://{request.host}"
            ):
                raise BookingError(403, "origin_forbidden", "Use this app from its own local page.")

    @app.after_request
    def secure_headers(response):
        response.headers.update(
            {
                "Content-Security-Policy": "default-src 'none'; script-src 'self'; "
                "style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; "
                "form-action 'none'; frame-ancestors 'none'",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
                "Cache-Control": "no-store",
            }
        )
        return response

    @app.errorhandler(BookingError)
    def booking_error(exception):
        return error(exception.status, exception.code, exception.message)

    @app.errorhandler(HTTPException)
    def http_error(exception):
        known = {
            400: ("invalid_request", "The request is invalid."),
            404: ("not_found", "The requested resource does not exist."),
            405: ("method_not_allowed", "That method is not supported."),
            413: ("request_too_large", "Request bodies must be at most 4096 bytes."),
            415: ("unsupported_media_type", "Send a JSON request body."),
        }
        code, message = known.get(
            exception.code, ("request_failed", "The request could not be processed.")
        )
        response = exception.get_response()
        response.set_data(app.json.dumps({"error": {"code": code, "message": message}}))
        response.content_type = "application/json"
        return response

    @app.errorhandler(sqlite3.Error)
    def database_error(exception):
        code = getattr(exception, "sqlite_errorcode", 0) & 255
        if code in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
            response = jsonify(
                error={"code": "database_busy", "message": "Database busy; retry this request."}
            )
            response.status_code = 503
            response.headers["Retry-After"] = "1"
            return response
        app.logger.error(
            "Database failure endpoint=%s type=%s sqlite_code=%s",
            request.endpoint or "unmatched",
            type(exception).__name__,
            code,
        )
        return error(500, "database_error", "The database request could not be completed.")

    @app.errorhandler(Exception)
    def unexpected_error(exception):
        app.logger.error(
            "Unexpected failure endpoint=%s type=%s",
            request.endpoint or "unmatched",
            type(exception).__name__,
        )
        return error(500, "internal_error", "The request could not be completed.")

    def payload(fields):
        if not request.is_json:
            raise BookingError(415, "unsupported_media_type", "Send a JSON request body.")
        data = request.get_data()
        # A server-terminated stream may stop at Flask's limit
        # without rejecting a complete JSON prefix. Peek at most one extra byte.
        if (
            request.environ.get("wsgi.input_terminated")
            and len(data) == app.config["MAX_CONTENT_LENGTH"]
            and request.input_stream.read(1)
        ):
            raise RequestEntityTooLarge()
        try:
            body = app.json.loads(data, object_pairs_hook=unique_object)
        except ValueError:
            raise BookingError(400, "invalid_json", "The body must contain valid JSON.") from None
        if not isinstance(body, dict) or set(body) != set(fields):
            raise BookingError(400, "invalid_request", "Provide exactly the expected JSON fields.")
        if body["actor"] not in ACTORS:
            raise BookingError(
                400, "invalid_actor", "Choose Avery or Jordan for this fictional demo."
            )
        return body

    @app.get("/")
    def home():
        return render_template("index.html")

    @app.get("/api/slots")
    def slots():
        return jsonify(slots=store.slots(), actors=list(ACTORS))

    @app.post("/api/reservations")
    def reserve():
        body = payload({"slot_id", "actor", "request_key"})
        if not isinstance(body["slot_id"], str) or not re.fullmatch(
            r"[A-Za-z0-9_:\-]{1,64}", body["slot_id"]
        ):
            raise BookingError(
                400, "invalid_slot", "Provide a slot id of at most 64 allowed characters."
            )
        if not isinstance(body["request_key"], str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,64}", body["request_key"]
        ):
            raise BookingError(
                400, "invalid_key", "Keys need 1-64 ASCII letters, digits, hyphens or underscores."
            )
        reservation, replayed = store.reserve(body["slot_id"], body["actor"], body["request_key"])
        return jsonify(reservation=reservation, replayed=replayed), 200 if replayed else 201

    @app.post("/api/reservations/<identifier>/cancel")
    def cancel(identifier):
        body = payload({"actor"})
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", identifier):
            raise BookingError(400, "invalid_reservation", "Provide a valid reservation id.")
        return jsonify(reservation=store.cancel(identifier, body["actor"]))

    @app.get("/health")
    def health():
        store.health()
        return jsonify(status="ok")

    return app
