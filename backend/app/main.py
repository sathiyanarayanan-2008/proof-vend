"""ProofVend 2.0 FastAPI Application Entrypoint.

Mounts:
- Canonical Phase 2 APIs: /api/health, /api/analytics/overview, /api/auth/*,
  /api/machines/*, /api/devices/*, /api/transactions/*
- Extended v2 workflow APIs: /api/v2/* (QR PNG, Razorpay, MQTT commands, Faults, Receipts PDF)
- WebSocket live stream: /ws/live
"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .database import SessionLocal, check_db_connection, init_db
from .exceptions import register_exception_handlers
from .logging_config import configure_logging
from .routers.auth import router as auth_router
from .routers.customer import router as customer_router
from .routers.devices import router as devices_router
from .routers.iot_phase6 import router as iot_p6_router
from .routers.machines import router as machines_router
from .routers.operator_phase4 import router as operator_p4_router
from .routers.payments_phase5 import router as payments_p5_router
from .routers.phase7 import router as phase7_router
from .routers.system import router as system_router
from .routers.transactions import router as transactions_router
from .routers.v2 import router as v2_router
from .seed import seed_database
from .seed_v2 import seed_v2_database
from .services.mqtt_service import mqtt_service
from .services.rate_limiter import RateLimitMiddleware
from .services.security_headers import SecurityHeadersMiddleware
from .websocket import ws_manager

settings = get_settings()
configure_logging(debug=settings.debug)
logger = logging.getLogger("proofvend.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ok, db_info = check_db_connection()
    if ok:
        init_db()
        with SessionLocal() as db:
            seed_database(db)
            seed_v2_database(db)
        logger.info("Database connected (%s) and initialized.", db_info)
    else:
        logger.error("Database connection FAILED on startup: %s", db_info)

    if settings.environment.lower() == "production" and settings.auth_dev_mode:
        logger.critical(
            "SECURITY WARNING: AUTH_DEV_MODE=true while ENVIRONMENT=production! Set AUTH_DEV_MODE=false immediately."
        )
    mqtt_service.start()
    logger.info(
        "ProofVend 2.0 API ready | env=%s | supabase_jwt=%s | razorpay=%s | mqtt=%s",
        settings.environment,
        settings.supabase_auth_configured,
        settings.razorpay_configured,
        mqtt_service.connected,
    )
    yield
    mqtt_service.stop()


app = FastAPI(
    title=settings.app_name,
    description=(
        "ProofVend 2.0 — IoT Smart Water Vending Backend "
        "(Pay Only For What You Actually Receive). "
        "Swagger docs available at /docs."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

safe_cors_origins = [o for o in settings.cors_origin_list if o != "*"]
register_exception_handlers(app)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=safe_cors_origins or ["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Device-API-Key", "X-Operator-Dev-Token", "X-Razorpay-Signature", "X-Razorpay-Event-Id"],
)

# Canonical Phase 2 routes
app.include_router(system_router)
app.include_router(auth_router)
app.include_router(customer_router)
app.include_router(machines_router)
app.include_router(operator_p4_router)
app.include_router(payments_p5_router)
app.include_router(iot_p6_router)
app.include_router(phase7_router)
app.include_router(devices_router)
app.include_router(transactions_router)

# Extended Phase 1 v2 workflow routes (QR PNG, Razorpay, Faults, Receipts PDF, Operator Overview)
app.include_router(v2_router)


@app.websocket("/ws/live")
async def websocket_live(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            if data.strip().lower() == "ping":
                await ws_manager.send_personal(
                    websocket,
                    {
                        "event": "pong",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "payload": {},
                    },
                )
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket)
    except Exception:
        await ws_manager.disconnect(websocket)
