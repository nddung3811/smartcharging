from __future__ import annotations

import asyncio
import hmac
import json
import os
from functools import lru_cache
from urllib.request import Request, urlopen

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from src.api.schemas.product_v2 import (
    CancelReservation,
    CheckInReservation,
    ContinueDriverConversation,
    ContinueOperatorConversation,
    CreateDriverRequest,
    CreateReservation,
    DriverLogin,
    DriverRegistration,
    DurableChargingObservation,
    ExplainDriverOffer,
    OperatorLogin,
    OperatorReservationCommand,
    ResetDriverDemo,
    RuntimeReoptimizationTrigger,
    SetDriverLocation,
    StartChargingSession,
    SubmitDriverSelection,
)
from src.product.conversation import (
    build_conversation_response,
    build_openai_conversation_request,
    build_operator_response,
    enhance_conversation_response,
)
from src.product.explanations import (
    build_offer_fact_bundle,
    build_openai_request,
    explain_offer,
    parse_openai_response,
)
from src.product.operator_auth import InvalidOperatorTokenError, OperatorTokenSigner, operator_auth_enabled
from src.product.persistence import (
    ChargingSessionError,
    ChargingSessionService,
    DurableRequestService,
    ReservationError,
    ReservationService,
    database_from_url,
)
from src.product.persistence.accounts import AccountConflictError, AccountService, InvalidCredentialsError
from src.product.persistence.notifications import NotificationService
from src.product.persistence.repositories import ConcurrentWriteError, IdempotencyConflictError
from src.product.persistence.service import RequestAccessError
from src.product.persistence.station_catalog import StationCatalogRepository
from src.product.session_tokens import AnonymousSessionSigner, DriverAccountSessionSigner, InvalidSessionTokenError

router = APIRouter(prefix="/api/product/v2", tags=["product-v2"])

DEVELOPMENT_SIGNING_KEY = "p036-development-session-signing-key-change-me"
DEVELOPMENT_OPERATOR_USERNAME = "operator@p036.local"
DEVELOPMENT_OPERATOR_PASSWORD = "P036-demo-operator!"


def _compact_operator_request(request: dict) -> dict:
    projection = request.get("projection") or {}
    offers = projection.get("offers") or []
    canonical = projection.get("canonical_request") or {}
    optimization = projection.get("optimization") or {}
    selection = projection.get("selection_intent") or {}
    reservation = projection.get("reservation") or {}
    charging = projection.get("charging_session") or {}
    return {
        "request_id": request["request_id"],
        "status": request["status"],
        "utterance": request["utterance"],
        "version": request["version"],
        "created_at": request["created_at"],
        "updated_at": request["updated_at"],
        "offer_count": sum(offer.get("status") == "VERIFIED_FEASIBLE" for offer in offers),
        "selected_station_id": selection.get("station_id"),
        "energy_deadline_at": canonical.get("energy_deadline_at"),
        "required_energy_kwh": canonical.get("required_energy_kwh"),
        "connector_type": canonical.get("connector_type"),
        "optimization_status": optimization.get("status"),
        "reservation_status": reservation.get("status"),
        "hold_until": reservation.get("hold_until"),
        "charging_status": charging.get("status"),
        "charging_eta": charging.get("estimated_completion_at"),
        "charging_source": charging.get("source_kind"),
    }


@lru_cache
def durable_request_service() -> DurableRequestService:
    app_env = os.getenv("APP_ENV", "development")
    database_url = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
    return DurableRequestService(database_from_url(database_url, app_env=app_env))


def account_service() -> AccountService:
    return AccountService(durable_request_service().database)


def reservation_service() -> ReservationService:
    return ReservationService(durable_request_service().database)


def notification_service() -> NotificationService:
    return NotificationService()


def charging_session_service() -> ChargingSessionService:
    return ChargingSessionService(durable_request_service().database)


@lru_cache
def anonymous_session_signer() -> AnonymousSessionSigner:
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    signing_key = os.getenv("P036_SESSION_SIGNING_KEY")
    if not signing_key and app_env == "production":
        raise RuntimeError("P036_SESSION_SIGNING_KEY is required in production")
    return AnonymousSessionSigner.from_text(signing_key or DEVELOPMENT_SIGNING_KEY)


@lru_cache
def driver_account_session_signer() -> DriverAccountSessionSigner:
    secret = os.getenv("P036_SESSION_SIGNING_KEY") or DEVELOPMENT_SIGNING_KEY
    ttl_seconds = min(max(int(os.getenv("P036_DRIVER_SESSION_TTL_SECONDS", "28800")), 300), 86_400)
    return DriverAccountSessionSigner.from_text(secret, ttl_seconds=ttl_seconds)


def driver_session_id(authorization: str = Header(alias="Authorization")) -> str:
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.casefold() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="anonymous session token required")
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    allow_anonymous = os.getenv("P036_ALLOW_ANONYMOUS_DRIVER", "true" if app_env == "test" else "false").lower() == "true"
    try:
        session_id = driver_account_session_signer().verify(token)
        if account_service().driver_for_session(session_id) is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="driver account required")
        return session_id
    except InvalidSessionTokenError:
        if allow_anonymous:
            try:
                return anonymous_session_signer().verify(token)
            except InvalidSessionTokenError as error:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(error)) from error
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="driver authentication required") from None


def _operator_token_signer() -> OperatorTokenSigner:
    secret = os.getenv("P036_SESSION_SIGNING_KEY") or DEVELOPMENT_SIGNING_KEY
    ttl_seconds = min(max(int(os.getenv("P036_OPERATOR_SESSION_TTL_SECONDS", "28800")), 300), 86_400)
    return OperatorTokenSigner.from_text(secret, ttl_seconds=ttl_seconds)


def require_operator(authorization: str | None = Header(alias="Authorization", default=None)) -> None:
    if not operator_auth_enabled():
        return
    scheme, separator, token = (authorization or "").partition(" ")
    if not separator or scheme.casefold() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="operator authentication required")
    try:
        _operator_token_signer().verify(token)
    except InvalidOperatorTokenError as error:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="operator authentication required") from error


@router.post("/operator/session")
def create_operator_session(body: OperatorLogin) -> dict[str, str | int]:
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    expected_username = os.getenv("P036_OPERATOR_USERNAME") or (
        DEVELOPMENT_OPERATOR_USERNAME if app_env != "production" else ""
    )
    expected_password = os.getenv("P036_OPERATOR_PASSWORD") or (
        DEVELOPMENT_OPERATOR_PASSWORD if app_env != "production" else ""
    )
    username_matches = bool(expected_username) and hmac.compare_digest(body.username.strip().casefold(), expected_username.casefold())
    password_matches = bool(expected_password) and hmac.compare_digest(body.password, expected_password)
    if operator_auth_enabled() and not (username_matches and password_matches):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid operator credentials")
    signer = _operator_token_signer()
    return {"access_token": signer.sign(), "expires_in": signer.ttl_seconds}


def _driver_account_payload(account) -> dict[str, str | int]:
    signer = driver_account_session_signer()
    return {
        "account_id": account.account_id,
        "email": account.email,
        "display_name": account.display_name,
        "session_id": account.driver_session_id,
        "session_token": signer.sign(account.driver_session_id),
        "expires_in": signer.ttl_seconds,
    }


@router.post("/driver/accounts", status_code=status.HTTP_201_CREATED)
def register_driver_account(body: DriverRegistration) -> dict[str, str | int]:
    existing_session_id = None
    if body.legacy_session_id or body.legacy_session_token:
        if not body.legacy_session_id or not body.legacy_session_token:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="complete legacy session proof required")
        try:
            verified = anonymous_session_signer().verify(body.legacy_session_token)
        except InvalidSessionTokenError as error:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid legacy session proof") from error
        if verified != body.legacy_session_id or account_service().driver_for_session(verified) is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="legacy session cannot be claimed")
        existing_session_id = verified
    try:
        account = account_service().register_driver(
            email=body.email,
            display_name=body.display_name,
            password=body.password,
            existing_session_id=existing_session_id,
        )
    except AccountConflictError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error
    return _driver_account_payload(account)


@router.post("/driver/session")
def create_driver_account_session(body: DriverLogin) -> dict[str, str | int]:
    try:
        account = account_service().authenticate_driver(email=body.email, password=body.password)
    except InvalidCredentialsError as error:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid driver credentials") from error
    return _driver_account_payload(account)


@router.get("/driver/me")
def get_driver_account(authorization: str = Header(alias="Authorization")) -> dict[str, str]:
    session_id = driver_session_id(authorization)
    account = account_service().driver_for_session(session_id)
    if account is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="driver account required")
    return {
        "account_id": account.account_id,
        "email": account.email,
        "display_name": account.display_name,
    }


@router.post("/driver/sessions", status_code=status.HTTP_201_CREATED)
def create_driver_session() -> dict[str, str]:
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    allow_anonymous = os.getenv("P036_ALLOW_ANONYMOUS_DRIVER", "true" if app_env == "test" else "false").lower() == "true"
    if not allow_anonymous:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="driver account registration required")
    session_id = durable_request_service().create_driver_session()
    return {
        "session_id": session_id,
        "session_token": anonymous_session_signer().sign(session_id),
    }


@router.post("/driver/requests", status_code=status.HTTP_201_CREATED)
def create_driver_request(
    request: CreateDriverRequest,
    session_id: str = Header(alias="X-Driver-Session", include_in_schema=False, default=""),
    authorization: str = Header(alias="Authorization"),
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=8, max_length=128),
) -> dict:
    verified_session_id = driver_session_id(authorization)
    if session_id and session_id != verified_session_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="session identity mismatch")
    try:
        return durable_request_service().create_request(
            driver_session_id=verified_session_id,
            utterance=request.utterance,
            idempotency_key=idempotency_key,
            defer_optimization=request.defer_optimization,
        )
    except IdempotencyConflictError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.get("/driver/requests")
def list_driver_requests(authorization: str = Header(alias="Authorization")) -> dict:
    session_id = driver_session_id(authorization)
    return {"requests": durable_request_service().list_requests(driver_session_id=session_id)}


@router.get("/driver/requests/{request_id}")
def get_driver_request(request_id: str, authorization: str = Header(alias="Authorization")) -> dict:
    session_id = driver_session_id(authorization)
    request = durable_request_service().get_driver_request(
        driver_session_id=session_id,
        request_id=request_id,
    )
    if request is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="request not found")
    return request


@router.post("/driver/requests/{request_id}/explanations")
def explain_driver_offer(
    request_id: str,
    body: ExplainDriverOffer,
    authorization: str = Header(alias="Authorization"),
) -> dict:
    session_id = driver_session_id(authorization)
    request = durable_request_service().get_driver_request(
        driver_session_id=session_id,
        request_id=request_id,
    )
    if request is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="request not found")
    try:
        facts = build_offer_fact_bundle(request, body.station_id)
    except LookupError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    return explain_offer(facts, live_completion=_live_explanation_completion())


@router.post("/driver/requests/{request_id}/conversation")
def continue_driver_conversation(
    request_id: str,
    body: ContinueDriverConversation,
    authorization: str = Header(alias="Authorization"),
) -> dict:
    session_id = driver_session_id(authorization)
    service = durable_request_service()
    request = service.get_driver_request(driver_session_id=session_id, request_id=request_id)
    if request is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="request not found")
    turns = service.list_conversation_turns(
        driver_session_id=session_id,
        request_id=request_id,
    )
    if not turns or turns[-1]["role"] != "driver" or turns[-1]["content"] != body.utterance:
        turns.append({"role": "driver", "content": body.utterance})
    assistant = build_conversation_response(request, turns)
    assistant = enhance_conversation_response(
        assistant,
        context={
            "role": "driver",
            "request_id": request_id,
            "request_version": request["version"],
            "request_status": request["status"],
            "recent_turns": turns[-10:],
            "facts": assistant["facts"],
            "missing_fields": assistant["missing_fields"],
            "verified_offers": [
                {
                    "station_id": offer.get("station_id"),
                    "station_name": (offer.get("station") or {}).get("name"),
                    "status": offer.get("status"),
                }
                for offer in (request.get("projection") or {}).get("offers", [])[:3]
            ],
            "reservation": (request.get("projection") or {}).get("reservation"),
            "charging_session": (request.get("projection") or {}).get("charging_session"),
        },
        live_completion=_live_conversation_completion(),
    )
    updated = service.record_conversation_exchange(
        driver_session_id=session_id,
        request_id=request_id,
        driver_content=body.utterance,
        assistant_content=assistant["reply"],
        context={
            "facts": assistant["facts"],
            "missing_fields": assistant["missing_fields"],
            "mode": assistant["mode"],
        },
    )
    return {"request": updated, "assistant": assistant}


@router.post("/driver/requests/{request_id}/location", status_code=status.HTTP_202_ACCEPTED)
def set_driver_location(
    request_id: str,
    request: SetDriverLocation,
    authorization: str = Header(alias="Authorization"),
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=8, max_length=128),
) -> dict:
    session_id = driver_session_id(authorization)
    payload = request.model_dump(mode="json", exclude={"expected_version"})
    try:
        return durable_request_service().set_location(
            driver_session_id=session_id,
            request_id=request_id,
            expected_version=request.expected_version,
            location_request=payload,
            idempotency_key=idempotency_key,
        )
    except RequestAccessError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except (ConcurrentWriteError, IdempotencyConflictError) as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.get("/driver/requests/{request_id}/events")
def list_driver_events(
    request_id: str,
    after_sequence: int = Query(default=0, ge=0),
    authorization: str = Header(alias="Authorization"),
) -> dict:
    session_id = driver_session_id(authorization)
    if durable_request_service().get_driver_request(driver_session_id=session_id, request_id=request_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="request not found")
    events = durable_request_service().list_events(after_sequence=after_sequence, request_id=request_id)
    return {"events": events, "next_cursor": events[-1]["sequence"] if events else after_sequence}


@router.get("/driver/requests/{request_id}/events/stream")
def stream_driver_events(
    request_id: str,
    after_sequence: int = Query(default=0, ge=0),
    authorization: str = Header(alias="Authorization"),
) -> StreamingResponse:
    session_id = driver_session_id(authorization)
    if durable_request_service().get_driver_request(driver_session_id=session_id, request_id=request_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="request not found")

    async def stream():
        cursor = after_sequence
        while True:
            events = durable_request_service().list_events(after_sequence=cursor, request_id=request_id)
            if events:
                for event in events:
                    cursor = event["sequence"]
                    yield f"id: {cursor}\nevent: {event['event_type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
            else:
                yield ": keep-alive\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.post("/driver/requests/{request_id}/selection")
def submit_driver_selection(
    request_id: str,
    request: SubmitDriverSelection,
    authorization: str = Header(alias="Authorization"),
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=8, max_length=128),
) -> dict:
    session_id = driver_session_id(authorization)
    try:
        return durable_request_service().submit_selection(
            driver_session_id=session_id,
            request_id=request_id,
            station_id=request.station_id,
            expected_version=request.expected_version,
            idempotency_key=idempotency_key,
        )
    except RequestAccessError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except (ConcurrentWriteError, IdempotencyConflictError) as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.post("/driver/requests/{request_id}/reservations", status_code=status.HTTP_201_CREATED)
def create_driver_reservation(
    request_id: str,
    body: CreateReservation,
    authorization: str = Header(alias="Authorization"),
) -> dict:
    try:
        return {"reservation": reservation_service().create(
            driver_session_id=driver_session_id(authorization),
            request_id=request_id,
            offer_id=body.offer_id,
            expected_request_version=body.expected_request_version,
        )}
    except ReservationError as error:
        code = str(error)
        http_status = status.HTTP_404_NOT_FOUND if code == "REQUEST_NOT_FOUND" else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=http_status, detail=code) from error
    except ConcurrentWriteError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.get("/driver/reservations/active")
def get_active_driver_reservation(authorization: str = Header(alias="Authorization")) -> dict:
    # The request projection remains the compatibility read model until R6
    # introduces a paginated reservation inbox and active-session home view.
    session_id = driver_session_id(authorization)
    active = [
        item["projection"].get("reservation")
        for item in durable_request_service().list_requests(driver_session_id=session_id)
        if (item.get("projection") or {}).get("reservation", {}).get("status") in {"RESERVED", "CHECKED_IN"}
    ]
    return {"reservations": active}


@router.get("/driver/notifications")
def list_driver_notifications(
    unread_only: bool = Query(default=False), authorization: str = Header(alias="Authorization")
) -> dict:
    return {"notifications": notification_service().list_for_driver(
        durable_request_service().database, driver_session_id=driver_session_id(authorization), unread_only=unread_only
    )}


@router.post("/driver/notifications/{notification_id}/read")
def mark_driver_notification_read(notification_id: str, authorization: str = Header(alias="Authorization")) -> dict:
    notification = notification_service().mark_read(
        durable_request_service().database, driver_session_id=driver_session_id(authorization), notification_id=notification_id
    )
    if notification is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="notification not found")
    return {"notification": notification}


@router.post("/driver/reservations/{reservation_id}/check-in")
def check_in_driver_reservation(
    reservation_id: str,
    body: CheckInReservation,
    authorization: str = Header(alias="Authorization"),
) -> dict:
    try:
        return {"reservation": reservation_service().check_in(
            driver_session_id=driver_session_id(authorization),
            reservation_id=reservation_id,
            expected_version=body.expected_version,
        )}
    except ReservationError as error:
        code = str(error)
        http_status = status.HTTP_404_NOT_FOUND if code == "RESERVATION_NOT_FOUND" else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=http_status, detail=code) from error
    except ConcurrentWriteError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.post("/driver/reservations/{reservation_id}/cancel")
def cancel_driver_reservation(
    reservation_id: str,
    body: CancelReservation,
    authorization: str = Header(alias="Authorization"),
) -> dict:
    try:
        return {"reservation": reservation_service().cancel(
            driver_session_id=driver_session_id(authorization),
            reservation_id=reservation_id,
            expected_version=body.expected_version,
            reason=body.reason,
        )}
    except ReservationError as error:
        code = str(error)
        http_status = status.HTTP_404_NOT_FOUND if code == "RESERVATION_NOT_FOUND" else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=http_status, detail=code) from error
    except ConcurrentWriteError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.post("/driver/reservations/{reservation_id}/charging", status_code=status.HTTP_201_CREATED)
def start_driver_charging_session(
    reservation_id: str,
    body: StartChargingSession,
    authorization: str = Header(alias="Authorization"),
) -> dict:
    if os.getenv("APP_ENV", "development").strip().lower() == "production":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="simulation controls are disabled")
    try:
        return {"charging_session": charging_session_service().start_from_reservation(
            driver_session_id=driver_session_id(authorization), reservation_id=reservation_id,
            source_kind=body.source_kind,
        )}
    except ChargingSessionError as error:
        code = str(error)
        http_status = status.HTTP_404_NOT_FOUND if code.endswith("NOT_FOUND") else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=http_status, detail=code) from error


@router.get("/driver/charging-sessions/active")
def get_active_driver_charging_session(authorization: str = Header(alias="Authorization")) -> dict:
    return {"charging_session": charging_session_service().active_for_driver(
        driver_session_id=driver_session_id(authorization)
    )}


@router.post("/driver/charging-sessions/{charging_session_id}/observations")
def observe_driver_charging_session(
    charging_session_id: str,
    body: DurableChargingObservation,
    authorization: str = Header(alias="Authorization"),
) -> dict:
    if os.getenv("APP_ENV", "development").strip().lower() == "production":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="simulation controls are disabled")
    try:
        return {"charging_session": charging_session_service().observe(
            driver_session_id=driver_session_id(authorization), charging_session_id=charging_session_id,
            source_event_id=body.source_event_id, status=body.status,
            delivered_energy_kwh=body.delivered_energy_kwh, power_kw=body.power_kw,
            observed_at=body.observed_at, expected_version=body.expected_version,
        )}
    except ChargingSessionError as error:
        code = str(error)
        http_status = status.HTTP_404_NOT_FOUND if code == "CHARGING_SESSION_NOT_FOUND" else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=http_status, detail=code) from error
    except ConcurrentWriteError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.post("/driver/demo/reset")
def reset_driver_demo(
    request: ResetDriverDemo,
    authorization: str = Header(alias="Authorization"),
) -> dict[str, int]:
    del request
    session_id = driver_session_id(authorization)
    return {"deleted_requests": durable_request_service().reset_driver_demo(session_id)}


@router.get("/operator/requests")
def list_operator_requests(
    compact: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    _: None = Depends(require_operator),
) -> dict:
    requests = durable_request_service().list_requests()[-limit:]
    if compact:
        requests = [_compact_operator_request(request) for request in requests]
    return {"requests": requests}


@router.get("/operator/requests/{request_id}")
def get_operator_request(request_id: str, _: None = Depends(require_operator)) -> dict:
    request = durable_request_service().get_request(request_id)
    if request is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="request not found")
    return request


@router.post("/operator/reservations/{reservation_id}/commands")
def intervene_operator_reservation(
    reservation_id: str,
    body: OperatorReservationCommand,
    _: None = Depends(require_operator),
) -> dict:
    try:
        return {"reservation": reservation_service().operator_intervene(
            reservation_id=reservation_id, action=body.action,
            expected_version=body.expected_version, reason=body.reason,
            extension_minutes=body.extension_minutes,
        )}
    except ReservationError as error:
        code = str(error)
        http_status = status.HTTP_404_NOT_FOUND if code == "RESERVATION_NOT_FOUND" else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=http_status, detail=code) from error
    except ConcurrentWriteError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.post("/operator/requests/{request_id}/assistant")
def continue_operator_conversation(
    request_id: str,
    body: ContinueOperatorConversation,
    _: None = Depends(require_operator),
) -> dict:
    service = durable_request_service()
    request = service.get_request(request_id)
    if request is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="request not found")
    events = service.list_events(request_id=request_id)
    assistant = build_operator_response(request, events, body.utterance)
    projection = request.get("projection") or {}
    assistant = enhance_conversation_response(
        assistant,
        context={
            "role": "operator",
            "request_id": request_id,
            "request_version": request["version"],
            "request_status": request["status"],
            "utterance": body.utterance,
            "canonical_request": projection.get("canonical_request") or {},
            "offers": (projection.get("offers") or [])[:3],
            "recent_events": events[-5:],
            "recent_turns": (projection.get("operator_conversation") or [])[-10:],
            "reservation": projection.get("reservation"),
            "charging_session": projection.get("charging_session"),
        },
        live_completion=_live_conversation_completion(),
    )
    updated = service.record_operator_exchange(
        request_id=request_id,
        operator_content=body.utterance,
        assistant_content=assistant["reply"],
        evidence_refs=assistant["evidence_refs"],
    )
    return {"request": updated, "assistant": assistant}


@router.get("/operator/events")
def list_operator_events(
    after_sequence: int = Query(default=0, ge=0),
    request_id: str | None = Query(default=None),
    _: None = Depends(require_operator),
) -> dict:
    events = durable_request_service().list_events(
        after_sequence=after_sequence,
        request_id=request_id,
    )
    return {"events": events, "next_cursor": events[-1]["sequence"] if events else after_sequence}


@router.post("/operator/reoptimization-events", status_code=status.HTTP_202_ACCEPTED)
def trigger_operator_reoptimization(
    request: RuntimeReoptimizationTrigger,
    _: None = Depends(require_operator),
) -> dict:
    try:
        return durable_request_service().trigger_reoptimization(
            reason=request.reason,
            trigger_event_id=request.event_id,
            source="RUNTIME" if request.reason != "ROLLING_TICK" else "SCHEDULER",
            request_id=request.request_id,
            event_payload=request.payload,
        )
    except RequestAccessError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error


@router.get("/stations")
def list_stations(
    q: str | None = Query(default=None, max_length=120),
    province_code: str | None = Query(default=None, max_length=30),
    connector_type: str | None = Query(default=None, pattern=r"^(CCS2|CHADEMO)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
) -> dict:
    with durable_request_service().database.transaction() as session:
        result = StationCatalogRepository(session).list_stations(
            query=q,
            province_code=province_code,
            connector_type=connector_type,
            page=page,
            page_size=page_size,
        )
    return {
        "stations": result.items,
        "page": result.page,
        "page_size": result.page_size,
        "total": result.total,
        "snapshot_version": result.snapshot_version,
    }


@router.get("/stations/nearby")
def nearby_stations(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    connector_type: str = Query(default="CCS2", pattern=r"^(CCS2|CHADEMO)$"),
    limit: int = Query(default=50, ge=1, le=100),
) -> dict:
    with durable_request_service().database.transaction() as session:
        repository = StationCatalogRepository(session)
        stations = repository.nearby(
            latitude=latitude,
            longitude=longitude,
            connector_type=connector_type,
            limit=limit,
        )
        snapshot_version = repository.current_snapshot_version()
    return {"stations": stations, "snapshot_version": snapshot_version}


@router.get("/stations/{station_id}")
def get_station(station_id: str) -> dict:
    with durable_request_service().database.transaction() as session:
        station = StationCatalogRepository(session).get_station(station_id)
    if station is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="station not found")
    return station


@router.get("/providers/status")
def provider_status() -> dict:
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    routing_url = os.getenv("P036_OSRM_BASE_URL")
    geocoder_url = os.getenv("P036_GEOCODER_BASE_URL")
    development_fallback = app_env in {"development", "test"}
    return {
        "routing": {
            "configured": bool(routing_url or development_fallback),
            "mode": "configured_endpoint" if routing_url else "development_public_fallback" if development_fallback else "unavailable",
        },
        "geocoding": {
            "configured": bool(geocoder_url or development_fallback),
            "mode": "configured_endpoint" if geocoder_url else "development_public_fallback" if development_fallback else "unavailable",
        },
        "live_traffic": False,
    }


def _live_explanation_completion():
    enabled = os.getenv("P036_DRIVER_EXPLANATION_LLM_ENABLED", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    api_key = os.getenv("OPENAI_API_KEY", "")
    if not enabled or os.getenv("P036_LLM_MODE", "deterministic").lower() != "live" or not api_key:
        return None
    model = os.getenv("P036_LLM_MODEL", "gpt-4o-mini")

    def complete(facts: dict) -> dict:
        body = json.dumps(build_openai_request(facts, model=model), ensure_ascii=False).encode("utf-8")
        request = Request(
            "https://api.openai.com/v1/responses",
            data=body,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        timeout = max(1.0, float(os.getenv("P036_DRIVER_EXPLANATION_TIMEOUT_SECONDS", "8")))
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 -- fixed official OpenAI endpoint.
            return parse_openai_response(json.loads(response.read()))

    return complete


def _live_conversation_completion():
    enabled = os.getenv("P036_CONVERSATION_LLM_ENABLED", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    api_key = os.getenv("OPENAI_API_KEY", "")
    if not enabled or os.getenv("P036_LLM_MODE", "deterministic").lower() != "live" or not api_key:
        return None
    model = os.getenv("P036_LLM_MODEL", "gpt-4o-mini")

    def complete(context: dict) -> dict:
        body = json.dumps(
            build_openai_conversation_request(context, model=model),
            ensure_ascii=False,
        ).encode("utf-8")
        request = Request(
            "https://api.openai.com/v1/responses",
            data=body,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        timeout = max(1.0, float(os.getenv("P036_CONVERSATION_TIMEOUT_SECONDS", "8")))
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 -- fixed official OpenAI endpoint.
            return parse_openai_response(json.loads(response.read()))

    return complete
