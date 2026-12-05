"""The FastAPI application: `/api/v1` (personal access tokens), health
endpoints, and (phase 6) the web UI. The scheduler runs in a background
thread of the same process (D-002)."""
import contextlib
import datetime
import threading

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select, text

from checkin import auth
from checkin.db.crypto import SecretBox
from checkin.db.engine import make_engine, make_sessionmaker
from checkin.db.models import SchedulerLock, User
from checkin.service import ServiceError
from checkin.web import sessions

BAD_TOKEN_LIMIT = (30, 60)  # bad tokens per client address per minute
MAX_BODY_BYTES = 1024 * 1024  # largest request body accepted, else 413 (D-030); real forms are a few KB


class AppState:
    def __init__(self, settings, sessionmaker, box, engine, scheduler):
        self.settings, self.Session, self.box, self.engine, self.scheduler = (
            settings, sessionmaker, box, engine, scheduler)
        self.bad_tokens = auth.RateLimiter(*BAD_TOKEN_LIMIT)
        self.logins = auth.RateLimiter(10, 300)  # sign-in attempts per user and per address
        self.device_starts = auth.RateLimiter(10, 600)  # agent sign-in codes per address
        self.device_codes = auth.RateLimiter(10, 300)  # wrong codes typed on /device, per user


def _state(request: Request) -> AppState:
    return request.app.state.checkin


def get_db(request: Request):
    """One transaction per request: committed on success, rolled back on error."""
    with _state(request).Session() as db:
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise


def client_address(request):
    return request.client.host if request.client else "unknown"


class Caller:
    def __init__(self, user, scopes, via):
        self.user, self.scopes, self.via = user, scopes, via

    @property
    def actor(self):
        return f"{self.user.username} ({self.via})"


def caller(request: Request, db=Depends(get_db)):
    """The authenticated person: a bearer token, or (phase 6) a web session."""
    state = _state(request)
    address = client_address(request)
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        if state.bad_tokens.blocked(address):
            raise HTTPException(429, "too many bad tokens; wait a minute")
        found = auth.find_token(db, header[7:].strip())
        if found is None:
            state.bad_tokens.hit(address)
            raise HTTPException(401, "invalid, expired or revoked token", headers={"WWW-Authenticate": "Bearer"})
        user, token = found
        # Save last_used_at now: a request must not hold SQLite's write lock while
        # it talks to ePortem or Slack (D-019).
        db.commit()
        return Caller(user, token.scopes.split(","), f"token {token.prefix}")
    web = getattr(request.state, "web_user", None)
    if web is not None:
        if request.method not in sessions.SAFE_METHODS and not sessions.csrf_ok(
                state.settings.secret_key.get_secret_value(), request.state.session_value,
                request.headers.get("x-csrf-token", "")):
            raise HTTPException(403, "missing or wrong X-CSRF-Token")
        return Caller(db.merge(web), ["admin"] if web.role == "admin" else ["write"], "web")
    raise HTTPException(401, "authentication required", headers={"WWW-Authenticate": "Bearer"})


def needs(scope):
    def check(who: Caller = Depends(caller)):
        if not auth.scopes_allow(who.scopes, scope):
            raise HTTPException(403, f"this needs the {scope} scope")
        if scope == "admin" and who.user.role != "admin":
            raise HTTPException(403, "admins only")
        return who
    return check


def ensure_first_admin(settings, sessionmaker):
    """CHECKIN_ADMIN_USERNAME/PASSWORD create an admin on start-up if none exists."""
    if not settings.admin_username:
        return False
    from checkin import service
    with sessionmaker.begin() as db:
        if db.scalar(select(User.id).where(User.role == "admin")):
            return False
        service.create_user(db, settings, "start-up", settings.admin_username,
                            settings.admin_password.get_secret_value(), settings.admin_email, role="admin")
        return True


def create_app(settings, sessionmaker=None, engine=None, scheduler=None, start_scheduler=False):
    from checkin.db.engine import migrate
    from checkin.scheduler.runner import Engine
    from checkin.scheduler.scheduler import Scheduler

    if sessionmaker is None:
        migrate(settings.effective_database_url)
        sessionmaker = make_sessionmaker(make_engine(settings.effective_database_url))
    box = SecretBox.from_settings(settings)
    engine = engine or Engine(settings)
    from checkin.ops import Heartbeat
    scheduler = scheduler or Scheduler(settings, sessionmaker, box, engine,
                                       heartbeat=Heartbeat(settings.heartbeat_url))
    ensure_first_admin(settings, sessionmaker)

    @contextlib.asynccontextmanager
    async def lifespan(app):
        thread = None
        if start_scheduler:
            thread = threading.Thread(target=scheduler.run_forever, name="checkin-scheduler", daemon=True)
            thread.start()
        yield
        if thread:
            scheduler.stop()
            thread.join(timeout=30)

    app = FastAPI(title="CheckIn", version="2.0.0", root_path=settings.root_path, lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None,
                  max_body_size=MAX_BODY_BYTES)
    app.state.checkin = AppState(settings, sessionmaker, box, engine, scheduler)

    csp = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
           "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/docs"):
            return response  # the API docs page loads its own scripts
        response.headers.setdefault("Content-Security-Policy", csp)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if settings.effective_secure_cookies:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    @app.middleware("http")
    async def load_web_session(request, call_next):
        """Who is signed in with the session cookie (None otherwise)."""
        value = request.cookies.get(sessions.COOKIE)
        request.state.session_value, request.state.web_user = value, None
        if value:
            with sessionmaker.begin() as db:
                user = sessions.load(db, value)
                if user is not None:
                    db.expunge(user)
                    request.state.web_user = user
        return await call_next(request)

    from checkin.web.ui import LoginRequired

    @app.exception_handler(LoginRequired)
    async def login_required(request, exc):
        from urllib.parse import quote
        target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(f"/login?next={quote(target)}", status_code=303)

    @app.exception_handler(ServiceError)
    async def service_error(request, exc):
        return JSONResponse({"detail": exc.problems}, status_code=exc.status)

    # HEAD too: uptime monitors (GlitchTip's ping, UptimeRobot...) often use it.
    @app.api_route("/healthz", methods=["GET", "HEAD"], include_in_schema=False)
    def healthz():
        return {"status": "ok"}

    @app.api_route("/readyz", methods=["GET", "HEAD"], include_in_schema=False)
    def readyz(request: Request):
        state = _state(request)
        problems = []
        try:
            with state.Session() as db:
                db.execute(text("SELECT 1"))
                if start_scheduler:
                    lock = db.get(SchedulerLock, "scheduler")
                    now = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
                    if lock is None or now - lock.heartbeat_at > datetime.timedelta(minutes=2):
                        problems.append("scheduler: no heartbeat in the last 2 minutes")
        except Exception as e:
            problems.append(f"database: {type(e).__name__}")
        if problems:
            return JSONResponse({"status": "unavailable", "problems": problems}, status_code=503)
        return {"status": "ready"}

    @app.get("/metrics", include_in_schema=False)
    def metrics(request: Request):
        """Prometheus metrics; needs `Authorization: Bearer <CHECKIN_METRICS_TOKEN>`."""
        import hmac

        from fastapi.responses import PlainTextResponse

        from checkin.ops import metrics_text
        token = settings.metrics_token.get_secret_value() if settings.metrics_token else None
        if not token:
            raise HTTPException(404, "metrics are off (CHECKIN_METRICS_TOKEN is not set)")
        presented = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(presented, token):
            raise HTTPException(401, "wrong metrics token")
        with _state(request).Session() as db:
            return PlainTextResponse(metrics_text(db), media_type="text/plain; version=0.0.4")

    from fastapi.staticfiles import StaticFiles

    from checkin.web.api import router
    from checkin.web.ui import HERE
    from checkin.web.ui import router as ui_router
    app.include_router(router, prefix="/api/v1")
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
    app.include_router(ui_router)
    return app
