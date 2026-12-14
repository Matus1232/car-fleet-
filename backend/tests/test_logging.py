import json
import logging
import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.request_logging import REQUEST_ID_HEADER, RequestLoggingMiddleware
from app.core.logging_setup import JsonFormatter, RequestContext, request_context
from app.main import app
from tests.conftest import PASSWORD, auth_headers


def _records(caplog, event: str) -> list[logging.LogRecord]:
    return [r for r in caplog.records if getattr(r, "event", None) == event]


def test_response_has_request_id(client):
    resp = client.get("/auth/me")
    assert len(resp.headers[REQUEST_ID_HEADER]) == 16


def test_valid_incoming_request_id_is_kept(client):
    resp = client.get("/auth/me", headers={REQUEST_ID_HEADER: "from-proxy-123"})
    assert resp.headers[REQUEST_ID_HEADER] == "from-proxy-123"


def test_invalid_incoming_request_id_is_replaced(client):
    resp = client.get("/auth/me", headers={REQUEST_ID_HEADER: "bad id\nfake log line"})
    assert resp.headers[REQUEST_ID_HEADER] != "bad id\nfake log line"
    assert len(resp.headers[REQUEST_ID_HEADER]) == 16


def test_request_is_logged_with_user_and_request_id(make_user, caplog):

    driver = make_user()
    caplog.set_level(logging.INFO)
    with TestClient(app, headers=auth_headers(driver)) as c:
        resp = c.get("/auth/me")

    [record] = _records(caplog, "request")
    assert record.method == "GET"
    assert record.path == "/auth/me"
    assert record.status_code == 200
    assert record.user_id == driver.id
    assert record.request_id == resp.headers[REQUEST_ID_HEADER]


def test_failed_login_is_logged_without_password(client, make_user, caplog):
    make_user(email="driver@example.com")
    caplog.set_level(logging.INFO)
    resp = client.post(
        "/auth/token", data={"username": "driver@example.com", "password": "wrong-pass-123"}
    )
    assert resp.status_code == 401

    [record] = _records(caplog, "login_failed")
    assert record.levelno == logging.WARNING
    assert record.email == "driver@example.com"
    assert record.reason == "wrong_password"
    assert "wrong-pass-123" not in caplog.text


def test_successful_login_is_logged_with_user(client, make_user, caplog):
    user = make_user(email="driver@example.com")
    caplog.set_level(logging.INFO)
    resp = client.post("/auth/token", data={"username": "driver@example.com", "password": PASSWORD})
    assert resp.status_code == 200

    [record] = _records(caplog, "login_succeeded")
    assert record.user_id == user.id
    assert PASSWORD not in caplog.text


def test_unhandled_error_is_logged_and_returns_request_id(caplog):
    # Malá samostatná aplikácia, aby sme do skutočnej nemuseli pridávať endpoint, ktorý padá.
    broken = FastAPI()
    broken.add_middleware(RequestLoggingMiddleware)

    @broken.get("/boom")
    def boom():
        raise RuntimeError("something broke")

    caplog.set_level(logging.INFO)
    with TestClient(broken) as c:
        resp = c.get("/boom")

    assert resp.status_code == 500
    request_id = resp.headers[REQUEST_ID_HEADER]
    assert resp.json() == {"detail": "Internal server error", "request_id": request_id}
    # Detail chyby ide len do logu, klient ho nevidí.
    assert "something broke" not in resp.text

    [error] = _records(caplog, "unhandled_error")
    assert error.levelno == logging.ERROR
    assert error.request_id == request_id
    assert error.exc_info is not None
    [request] = _records(caplog, "request")
    assert request.status_code == 500


def test_json_formatter_outputs_one_line_with_context():
    token = request_context.set(RequestContext(request_id="abc123", user_id=7))
    try:
        logger = logging.getLogger("test.json")
        try:
            raise ValueError("bad\nvalue")
        except ValueError:
            record = logger.makeRecord(
                logger.name,
                logging.WARNING,
                __file__,
                1,
                "Hello %s",
                ("world",),
                exc_info=sys.exc_info(),
                extra={"event": "test", "vehicle_id": 5},
            )
    finally:
        request_context.reset(token)

    line = JsonFormatter().format(record)
    assert "\n" not in line  # jeden záznam = jeden riadok, aj s tracebackom
    data = json.loads(line)
    assert data["level"] == "warn"
    assert data["message"] == "Hello world"
    assert data["request_id"] == "abc123"
    assert data["user_id"] == 7
    assert data["event"] == "test"
    assert data["vehicle_id"] == 5
    assert "ValueError" in data["exception"]
