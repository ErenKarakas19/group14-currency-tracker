"""Tek tip JSON hata formatı ve hata handler'ları.

Tüm hatalar şu biçimde döner:
    {"error": {"code": "VALIDATION_ERROR", "message": "...", "details": {...}}}
"""
import logging

from flask import jsonify
from werkzeug.exceptions import HTTPException

logger = logging.getLogger(__name__)


class APIError(Exception):
    """İstemciye anlamlı bir hata döndürmek için fırlatılan temel exception."""

    def __init__(self, status_code, code, message, details=None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


class ValidationError(APIError):
    def __init__(self, message, details=None):
        super().__init__(400, "VALIDATION_ERROR", message, details)


class NotFoundError(APIError):
    def __init__(self, message, details=None):
        super().__init__(404, "NOT_FOUND", message, details)


class ConflictError(APIError):
    def __init__(self, message, details=None):
        super().__init__(409, "CONFLICT", message, details)


def error_response(status_code, code, message, details=None):
    body = {"error": {"code": code, "message": message}}
    if details:
        body["error"]["details"] = details
    return jsonify(body), status_code


def register_error_handlers(app):
    @app.errorhandler(APIError)
    def handle_api_error(err):
        return error_response(err.status_code, err.code, err.message, err.details)

    @app.errorhandler(HTTPException)
    def handle_http_exception(err):
        # 404 (bilinmeyen URL), 405 (yanlış method) vb. de JSON dönsün
        code = (err.name or "HTTP_ERROR").upper().replace(" ", "_")
        return error_response(err.code, code, err.description)

    @app.errorhandler(Exception)
    def handle_unexpected(err):
        logger.exception("Unhandled error")
        return error_response(500, "INTERNAL_ERROR", "An unexpected error occurred.")
