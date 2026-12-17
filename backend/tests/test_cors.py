from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.api.v1.router import api_router
from app.core.config import Settings
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.orgs import OrgResponse


def _build_cors_test_app(
    cors_origins: str = "https://zbrain-app.vercel.app/",
    app_frontend_url: str = "https://zbrain-preview.vercel.app/login",
    cors_origin_regex: str = "",
) -> FastAPI:
    cfg = Settings(
        CORS_ORIGINS=cors_origins,
        APP_FRONTEND_URL=app_frontend_url,
        CORS_ORIGIN_REGEX=cors_origin_regex,
    )
    test_app = FastAPI()

    @test_app.middleware("http")
    async def _catch_err(request: Request, call_next):
        try:
            return await call_next(request)
        except Exception:
            return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    test_app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_origin_regex=cfg.cors_origin_regex_value,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    test_app.include_router(api_router, prefix="/api/v1")
    return test_app


def test_cors_origin_normalization_and_no_wildcard():
    cfg = Settings(
        CORS_ORIGINS='*, "https://ZBrain.Vercel.app/dashboard" , http://localhost:5173/',
        APP_FRONTEND_URL="https://zbrain-custom.example.com/app",
    )
    assert "*" not in cfg.cors_origin_list
    assert cfg.cors_origin_list == [
        "https://zbrain.vercel.app",
        "http://localhost:5173",
        "https://zbrain-custom.example.com",
    ]
    assert cfg.cors_regex_valid is True

    bad_regex = Settings(CORS_ORIGIN_REGEX="[unclosed")
    assert bad_regex.cors_regex_valid is False
    assert bad_regex.cors_origin_regex_value is None


def test_health_exposes_sanitized_cors_diagnostics():
    from app.main import app as prod_app

    client = TestClient(prod_app)
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert "cors" in body
    assert isinstance(body["cors"]["allowed_origins"], list)
    assert isinstance(body["cors"]["regex_configured"], bool)
    assert isinstance(body["cors"]["regex_compiled"], bool)


def test_allowed_production_origin_and_options_preflight():
    origin = "https://frontend-3p3xpgd0g-hariharans-projects-e1441220.vercel.app"
    for app in (
        _build_cors_test_app(cors_origins=origin, app_frontend_url=""),
        _build_cors_test_app(
            cors_origins="http://localhost:5173",
            app_frontend_url="",
            cors_origin_regex=r"https://frontend-[a-z0-9-]+-hariharans-projects-e1441220\.vercel\.app",
        ),
    ):
        client = TestClient(app)
        for path, method in (
            ("/api/v1/auth/me", "GET"),
            ("/api/v1/orgs", "GET"),
            ("/api/v1/orgs", "POST"),
        ):
            res = client.options(
                path,
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": method,
                    "Access-Control-Request-Headers": "authorization,content-type",
                },
            )
            assert res.status_code == 200, f"{method} {path}: {res.text}"
            assert res.headers.get("access-control-allow-origin") == origin
            assert res.headers.get("access-control-allow-credentials") == "true"
            assert method in (res.headers.get("access-control-allow-methods") or "")


def test_org_creation_returns_cors_headers_on_success_and_errors(monkeypatch):
    from contextlib import contextmanager
    from app.api.v1 import orgs as orgs_api

    @contextmanager
    def _fake_rls_session(_user):
        yield object()

    def _fake_create_org(_db, _user, payload):
        now = datetime.now(timezone.utc)
        return OrgResponse(
            id=uuid4(),
            name=payload.name,
            slug=payload.slug,
            description=payload.description,
            role="owner",
            created_at=now,
            updated_at=now,
        )

    app = _build_cors_test_app()
    origin = "https://zbrain-app.vercel.app"
    client = TestClient(app, raise_server_exceptions=False)

    # 1. Unauthenticated (401) still carries CORS headers
    unauth = client.post(
        "/api/v1/orgs",
        json={"name": "Acme", "slug": "acme"},
        headers={"Origin": origin},
    )
    assert unauth.status_code == 401
    assert unauth.headers.get("access-control-allow-origin") == origin

    # 2. Authenticated 201 organization creation carries CORS headers
    fake_user = AuthenticatedUser(id=uuid4(), email="owner@example.com", full_name="Owner")
    app.dependency_overrides[get_current_user] = lambda: fake_user
    monkeypatch.setattr(orgs_api, "rls_session", _fake_rls_session)
    monkeypatch.setattr(orgs_api.org_service, "create_organization", _fake_create_org)

    ok = client.post(
        "/api/v1/orgs",
        json={"name": "Acme Corp", "slug": "acme-corp"},
        headers={"Origin": origin},
    )
    assert ok.status_code == 201
    assert ok.headers.get("access-control-allow-origin") == origin
    assert ok.json()["slug"] == "acme-corp"

    # 3. Unhandled 500 error still carries CORS headers
    def _boom(_db, _user, _payload):
        raise RuntimeError("simulated db failure")

    monkeypatch.setattr(orgs_api.org_service, "create_organization", _boom)
    err = client.post(
        "/api/v1/orgs",
        json={"name": "Acme Corp", "slug": "acme-corp"},
        headers={"Origin": origin},
    )
    assert err.status_code == 500
    assert err.headers.get("access-control-allow-origin") == origin


def test_disallowed_origin_is_rejected():
    app = _build_cors_test_app()
    client = TestClient(app)
    bad_origin = "https://evil-attacker.example.com"

    preflight = client.options(
        "/api/v1/orgs",
        headers={
            "Origin": bad_origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert preflight.status_code == 400
    assert preflight.headers.get("access-control-allow-origin") is None

    get_res = client.get("/api/v1/health", headers={"Origin": bad_origin})
    assert get_res.status_code == 200
    assert get_res.headers.get("access-control-allow-origin") is None
