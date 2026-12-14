"""FastAPI application entry point.

Multi-Currency Exchange & Weather-Aware Logistics Quote API
IT Simplera — Python Development, Week 4 Task 4
Author: Muhammad Hashir

Run with:  uvicorn app.main:app --reload
Docs at:   http://127.0.0.1:8000/docs   (Swagger UI)
           http://127.0.0.1:8000/redoc  (ReDoc)
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.routers.quotes import router as quotes_router

ERROR_NAMES = {
    400: "Bad Request",
    404: "Not Found",
    422: "Validation Error",
    500: "Internal Server Error",
    502: "Bad Gateway",
    504: "Gateway Timeout",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown hook (stateless service: nothing to initialize)."""
    yield


app = FastAPI(
    title="Weather-Aware Logistics Quote API",
    description=(
        "A FastAPI microservice that integrates live weather and currency "
        "exchange APIs to produce weather-adjusted, multi-currency shipping "
        "quotes. Built by Muhammad Hashir for IT Simplera (Week 4, Task 4)."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(quotes_router)


@app.get("/", tags=["Health"], summary="Service health and endpoint index")
def root() -> dict:
    return {
        "service": "Weather-Aware Logistics Quote API",
        "status": "running",
        "version": "1.0.0",
        "endpoints": {
            "rates": "GET /api/v1/rates?base=USD&target=PKR",
            "weather": "GET /api/v1/weather/{city}",
            "quotes": "POST /api/v1/quotes",
            "swagger_docs": "/docs",
            "redoc": "/redoc",
        },
    }


def _error_response(status_code: int, detail: str) -> JSONResponse:
    """Uniform JSON error payload: {status_code, error, detail}."""
    return JSONResponse(
        status_code=status_code,
        content={
            "status_code": status_code,
            "error": ERROR_NAMES.get(status_code, "Error"),
            "detail": detail,
        },
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return _error_response(exc.status_code, str(exc.detail))


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    first_error = exc.errors()[0]
    field = ".".join(str(part) for part in first_error["loc"])
    detail = f"Invalid input at '{field}': {first_error['msg']}"
    return _error_response(422, detail)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # Never leak raw Python tracebacks to API clients.
    return _error_response(500, "An unexpected server error occurred.")
