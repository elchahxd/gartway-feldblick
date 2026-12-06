"""Fehlerbehandlung der HTTP-Schnittstelle."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from starlette.exceptions import HTTPException as StarletteHTTPException

from feldblick.errors import (
    AppError,
    AuthenticationError,
    MethodNotAllowedError,
    NotFoundError,
    PermissionDeniedError,
    ValidationFailedError,
)
from feldblick.logs import describe_exception, get_logger, request_id_var

log = get_logger("feldblick.errors")


def error_response(exc: AppError) -> JSONResponse:
    headers = {}
    if "retry_after" in exc.context:
        headers["Retry-After"] = str(int(exc.context["retry_after"]))
    return JSONResponse(exc.payload(request_id_var.get()), status_code=exc.status, headers=headers)


# Zeichen, die PostgreSQL in Text nicht speichert, etwa NUL. Sie sind eine ungültige Eingabe.
INVALID_TEXT = frozenset({"CharacterNotInRepertoireError", "UntranslatableCharacterError"})


def _invalid_text(exc: BaseException) -> bool:
    seen: set[int] = set()
    stack: list[BaseException | None] = [exc]
    while stack:
        current = stack.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        if type(current).__name__ in INVALID_TEXT:
            return True
        orig = getattr(current, "orig", None)
        stack += [current.__cause__, current.__context__]
        if isinstance(orig, BaseException):
            stack.append(orig)
    return False


def allowed_methods(path: str) -> str:
    """Alle Methoden einer Adresse, auch wenn sie auf mehrere Routen verteilt sind."""
    from feldblick.server.app import api_routes

    methods = {m for r in api_routes() if r.path_regex.match(path) for m in r.methods or ()}
    return ", ".join(sorted(methods))


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_request: Request, exc: AppError) -> JSONResponse:
        level = log.warning if exc.status >= 500 else log.info
        level("app_error", extra={"code": exc.code, "status": exc.status})
        return error_response(exc)

    @app.exception_handler(RequestValidationError)
    async def _validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = sorted(
            {".".join(str(p) for p in err.get("loc", ())[1:]) for err in exc.errors()} - {""}
        )
        log.info("validation_error", extra={"fields": fields})
        return error_response(ValidationFailedError(fields=fields))

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        mapping: dict[int, AppError] = {
            401: AuthenticationError(),
            403: PermissionDeniedError(),
            404: NotFoundError(),
            405: MethodNotAllowedError(),
        }
        error = mapping.get(exc.status_code)
        if error is None:
            response = JSONResponse(
                AppError().payload(request_id_var.get()), status_code=exc.status_code
            )
        else:
            response = error_response(error)
        # Kopfzeilen wie Allow bei 405 bleiben erhalten. Allow nennt alle Routen der Adresse.
        for name, value in (exc.headers or {}).items():
            response.headers[name] = value
        if exc.status_code == 405:
            fallback = (exc.headers or {}).get("Allow", "")
            response.headers["Allow"] = allowed_methods(request.url.path) or fallback
        return response

    @app.exception_handler(DBAPIError)
    async def _database(_request: Request, exc: DBAPIError) -> JSONResponse:
        if _invalid_text(exc):
            log.info("validation_error", extra={"fields": ["text"]})
            return error_response(ValidationFailedError())
        log.error("unexpected_error", extra={"exception_info": describe_exception(exc)})
        return error_response(AppError())

    @app.exception_handler(Exception)
    async def _unexpected(_request: Request, exc: Exception) -> JSONResponse:
        log.error("unexpected_error", extra={"exception_info": describe_exception(exc)})
        return error_response(AppError())
