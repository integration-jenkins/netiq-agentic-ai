"""FastAPI application factory and composition root.

Routes are declared in configs/api_routes.yaml and registered here.
"""

import logging
import sys
from contextlib import asynccontextmanager
from importlib import import_module

from fastapi import FastAPI

from src.api.middleware import RequestLogMiddleware
from src.observability.logging import setup_logging
from src.security.netiq_login import router as netiq_auth_router
from src.settings.env import settings
from src.settings.loader import ConfigurationError, load_yaml_file


def load_api_routes() -> list[dict]:
    data = load_yaml_file(settings.config_dir / "api_routes.yaml")
    routes = data.get("api_routes") if isinstance(data, dict) else None
    if not routes:
        raise ConfigurationError("configs/api_routes.yaml must define 'api_routes'")
    return routes


def _keep_full_cpu_speed() -> None:
    """Stop Windows 11 from running this server in "efficiency mode" (slow cores, low clock).

    Windows does that to a program whose terminal is in the background, e.g. while someone uses the
    chat in the browser. Measured 4 Dec: the knowledge search then took 5-6 s instead of 0.7-0.8 s.
    No effect on other systems.
    """
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    class _PowerThrottling(ctypes.Structure):
        _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

    # Version 1; ControlMask = EXECUTION_SPEED; StateMask 0 = never throttle. 4 = ProcessPowerThrottling.
    state = _PowerThrottling(1, 1, 0)
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    if not kernel32.SetProcessInformation(wintypes.HANDLE(kernel32.GetCurrentProcess()), 4,
                                          ctypes.byref(state), ctypes.sizeof(state)):
        logging.getLogger(__name__).warning("power_throttling_opt_out_failed")


@asynccontextmanager
async def _lifespan(app: FastAPI):
    """At start-up, keep full CPU speed and warm up the knowledge search in the background."""
    _keep_full_cpu_speed()
    try:
        from app.knowledge import warm_up

        warm_up.start_warm_up()
    except Exception as exc:  # a failed warm-up must never stop the server
        logging.getLogger(__name__).warning("knowledge_warm_up_not_started", extra={"error_type": type(exc).__name__})
    yield


def create_app() -> FastAPI:
    setup_logging()  # logs/ files per component, configs/logging.yaml
    app = FastAPI(title="NetIQ Agentic AI", version="0.1.0", lifespan=_lifespan)

    seen: set[tuple[str, str]] = set()
    for route in load_api_routes():
        key = (route["method"].upper(), route["path"])
        if key in seen:
            raise ConfigurationError(f"Duplicate API route in api_routes.yaml: {key}")
        seen.add(key)

        module_path, _, func_name = route["handler"].partition(":")
        try:
            handler = getattr(import_module(module_path), func_name)
        except (ImportError, AttributeError) as exc:
            raise ConfigurationError(f"Route '{route['id']}': cannot load handler '{route['handler']}'") from exc

        summary = route["summary"]
        if route.get("status") == "stub":
            summary += " [not implemented]"
        app.add_api_route(
            route["path"],
            handler,
            methods=[route["method"].upper()],
            tags=[route["tag"]],
            summary=summary,
            description=route.get("description"),
            include_in_schema=route.get("in_schema", True),
            name=route["id"],
        )

    if netiq_auth_router is not None:
        app.include_router(netiq_auth_router)

    app.add_middleware(RequestLogMiddleware)  # request ID + one api.log line per request
    return app


app = create_app()
