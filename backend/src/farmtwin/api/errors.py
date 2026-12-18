"""JSON error responses: {"error": "<code>", "message": "<text>"}."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from farmtwin.services.errors import ServiceError


class APIError(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict | None = None):
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers


def unauthorized(code: str, message: str) -> APIError:
    return APIError(401, code, message, headers={"WWW-Authenticate": "Bearer"})


def install(app: FastAPI) -> None:
    @app.exception_handler(APIError)
    async def _handle(_: Request, exc: APIError) -> JSONResponse:
        return JSONResponse(
            {"error": exc.code, "message": exc.message},
            status_code=exc.status,
            headers=exc.headers,
        )

    @app.exception_handler(ServiceError)
    async def _handle_service(_: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(
            {"error": exc.code, "message": exc.message, **exc.details}, status_code=exc.status
        )
