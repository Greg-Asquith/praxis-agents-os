# apps/api/core/rate_limiting.py

"""
IP-based rate limiting.

Auth budgets are stored in PostgreSQL so they survive restarts. General request
budgets are counted in process memory because the API runs as one instance.
"""

import hashlib
import logging
import math
import re
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from ipaddress import ip_address, ip_network

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_async_db_session_factory
from core.exceptions.general import RateLimitError
from core.request_paths import redact_capability_path
from core.settings import settings
from models.rate_limiting import RateLimitAttempt

logger = logging.getLogger(__name__)

# Caps general-budget memory; expired windows are dropped first.
_MEMORY_BUCKET_LIMIT = 20_000


class RateLimitResult:
    """Result of a rate limit check."""

    def __init__(
        self,
        allowed: bool,
        attempts: int,
        limit: int | None,
        window_seconds: int,
        reset_time: datetime,
        retry_after: int | None = None,
    ):
        self.allowed = allowed
        self.attempts = attempts
        self.limit = limit
        self.window_seconds = window_seconds
        self.reset_time = reset_time
        self.retry_after = retry_after  # Seconds until next attempt allowed


class RateLimiter:
    """Rate limiter with durable auth budgets and in-memory general budgets."""

    def __init__(self):
        self.enabled = settings.RATE_LIMIT_ENABLED

        # Default rate limits from config
        self.default_limits = {
            "requests_per_minute": (settings.RATE_LIMIT_REQUESTS_PER_MINUTE, 60),
            "requests_per_hour": (settings.RATE_LIMIT_REQUESTS_PER_HOUR, 3600),
            "login_attempts": (settings.RATE_LIMIT_LOGIN_ATTEMPTS_PER_HOUR, 3600),
            "registration": (settings.RATE_LIMIT_REGISTRATION_PER_DAY, 86400),
            "password_reset": (settings.RATE_LIMIT_PASSWORD_RESET_PER_DAY, 86400),
        }
        self._memory_buckets: dict[tuple[str, str, str], tuple[datetime, int]] = {}

    def check_memory_rate_limit(self, ip: str, endpoint: str, limit_type: str) -> RateLimitResult:
        """Consume one attempt from a general budget held in this process."""
        unchecked = self._unchecked_result(ip)
        if unchecked is not None:
            return unchecked

        limit, window_seconds = self.default_limits[limit_type]
        now = datetime.now(UTC)
        window_start = self._window_start(now, window_seconds)
        key = (ip, endpoint, limit_type)
        bucket_start, attempts = self._memory_buckets.get(key, (window_start, 0))
        attempts = attempts + 1 if bucket_start == window_start else 1
        self._memory_buckets[key] = (window_start, attempts)
        if len(self._memory_buckets) > _MEMORY_BUCKET_LIMIT:
            self._prune_memory_buckets(now)

        reset_time = window_start + timedelta(seconds=window_seconds)
        allowed = attempts <= limit
        return RateLimitResult(
            allowed=allowed,
            attempts=attempts,
            limit=limit,
            window_seconds=window_seconds,
            reset_time=reset_time,
            retry_after=None if allowed else self._seconds_until(reset_time, now),
        )

    def _prune_memory_buckets(self, now: datetime) -> None:
        """Drop expired windows, then the oldest buckets if still over the cap."""
        for key, (window_start, _) in list(self._memory_buckets.items()):
            window_seconds = self.default_limits[key[2]][1]
            if window_start + timedelta(seconds=window_seconds) <= now:
                del self._memory_buckets[key]
        if len(self._memory_buckets) > _MEMORY_BUCKET_LIMIT:
            # Evict to 90% so a full table isn't rescanned on every request.
            overflow = len(self._memory_buckets) - _MEMORY_BUCKET_LIMIT * 9 // 10
            for key in list(self._memory_buckets)[:overflow]:
                del self._memory_buckets[key]

    def _unchecked_result(self, ip: str) -> RateLimitResult | None:
        """Return the fixed result for a disabled limiter or an invalid IP."""
        if not self.enabled:
            return RateLimitResult(
                allowed=True,
                attempts=0,
                limit=None,
                window_seconds=0,
                reset_time=datetime.now(UTC),
            )
        try:
            ip_address(ip)
        except ValueError:
            # If IP is invalid, apply most restrictive limit
            logger.warning("Invalid IP address for rate limit: %s", ip)
            return RateLimitResult(
                allowed=False,
                attempts=999,
                limit=1,
                window_seconds=3600,
                reset_time=datetime.now(UTC) + timedelta(hours=1),
                retry_after=3600,
            )
        return None

    async def check_subject_limit(
        self,
        subject: str,
        *,
        limit_type: str,
        limit: int,
        window_seconds: int = 86_400,
        db: AsyncSession | None = None,
    ) -> RateLimitResult:
        """Counts one use against a person or a workspace instead of a client address."""
        return await self.check_rate_limit(
            ip="0.0.0.0",  # noqa: S104 - documented sentinel for a subject key
            endpoint=subject,
            limit_type=limit_type,
            custom_limit=limit,
            custom_window=window_seconds,
            db=db,
        )

    async def check_rate_limit(
        self,
        ip: str,
        endpoint: str,
        limit_type: str = "requests_per_minute",
        custom_limit: int | None = None,
        custom_window: int | None = None,
        db: AsyncSession | None = None,
    ) -> RateLimitResult:
        """
        Check if request is within rate limits.

        Args:
            ip: Client IP address
            endpoint: API endpoint being accessed
            limit_type: Type of limit to apply
            custom_limit: Override default limit
            custom_window: Override default window (seconds)
            db: Database session (optional)
        """
        unchecked = self._unchecked_result(ip)
        if unchecked is not None:
            return unchecked

        # Get limit configuration
        if custom_limit is not None and custom_window is not None:
            limit, window_seconds = custom_limit, custom_window
        elif limit_type in self.default_limits:
            limit, window_seconds = self.default_limits[limit_type]
        else:
            # Default to per-minute limit
            limit, window_seconds = self.default_limits["requests_per_minute"]

        # Use provided session or get new one
        if db is None:
            session_factory = get_async_db_session_factory()
            async with session_factory() as session:
                try:
                    result = await self._check_rate_limit_db(
                        session, ip, endpoint, limit_type, limit, window_seconds
                    )
                    await session.commit()
                    return result
                except Exception:
                    await session.rollback()
                    raise
        else:
            return await self._check_rate_limit_db(
                db, ip, endpoint, limit_type, limit, window_seconds
            )

    async def _check_rate_limit_db(
        self,
        db: AsyncSession,
        ip: str,
        endpoint: str,
        limit_type: str,
        limit: int,
        window_seconds: int,
    ) -> RateLimitResult:
        """Internal method to check rate limits using database."""
        now = datetime.now(UTC)
        window_start = self._window_start(now, window_seconds)
        reset_time = window_start + timedelta(seconds=window_seconds)

        insert_stmt = insert(RateLimitAttempt).values(
            ip_address=ip,
            endpoint=endpoint,
            limit_type=limit_type,
            window_seconds=window_seconds,
            attempts=1,
            window_start=window_start,
            updated_at=now,
        )
        stmt = insert_stmt.on_conflict_do_update(
            index_elements=[
                RateLimitAttempt.ip_address,
                RateLimitAttempt.endpoint,
                RateLimitAttempt.limit_type,
                RateLimitAttempt.window_seconds,
                RateLimitAttempt.window_start,
            ],
            set_={
                "attempts": RateLimitAttempt.attempts + 1,
                "updated_at": now,
            },
        ).returning(RateLimitAttempt.attempts)

        result = await db.execute(stmt)
        attempts = result.scalar_one()

        allowed = attempts <= limit
        retry_after = None if allowed else self._seconds_until(reset_time, now)

        return RateLimitResult(
            allowed=allowed,
            attempts=attempts,
            limit=limit,
            window_seconds=window_seconds,
            reset_time=reset_time,
            retry_after=retry_after,
        )

    async def get_rate_limit_status(
        self,
        ip: str,
        endpoint: str,
        limit_type: str = "requests_per_minute",
        db: AsyncSession | None = None,
    ) -> RateLimitResult:
        """Read a rate-limit bucket without consuming an attempt."""
        unchecked = self._unchecked_result(ip)
        if unchecked is not None:
            return unchecked

        limit, window_seconds = self.default_limits.get(
            limit_type,
            self.default_limits["requests_per_minute"],
        )
        if db is None:
            session_factory = get_async_db_session_factory()
            async with session_factory() as session:
                return await self._get_rate_limit_status_db(
                    session,
                    ip,
                    endpoint,
                    limit_type,
                    limit,
                    window_seconds,
                )
        return await self._get_rate_limit_status_db(
            db,
            ip,
            endpoint,
            limit_type,
            limit,
            window_seconds,
        )

    async def _get_rate_limit_status_db(
        self,
        db: AsyncSession,
        ip: str,
        endpoint: str,
        limit_type: str,
        limit: int,
        window_seconds: int,
    ) -> RateLimitResult:
        now = datetime.now(UTC)
        window_start = self._window_start(now, window_seconds)
        reset_time = window_start + timedelta(seconds=window_seconds)
        attempts = (
            await db.scalar(
                select(RateLimitAttempt.attempts).where(
                    RateLimitAttempt.ip_address == ip,
                    RateLimitAttempt.endpoint == endpoint,
                    RateLimitAttempt.limit_type == limit_type,
                    RateLimitAttempt.window_seconds == window_seconds,
                    RateLimitAttempt.window_start == window_start,
                )
            )
            or 0
        )
        allowed = attempts < limit
        return RateLimitResult(
            allowed=allowed,
            attempts=attempts,
            limit=limit,
            window_seconds=window_seconds,
            reset_time=reset_time,
            retry_after=None if allowed else self._seconds_until(reset_time, now),
        )

    @staticmethod
    def _window_start(now: datetime, window_seconds: int) -> datetime:
        bucket_epoch = int(now.timestamp()) // window_seconds * window_seconds
        return datetime.fromtimestamp(bucket_epoch, UTC)

    @staticmethod
    def _seconds_until(reset_time: datetime, now: datetime) -> int:
        return max(1, math.ceil((reset_time - now).total_seconds()))


# Global rate limiter instance
rate_limiter = RateLimiter()

_UUID_SEGMENT = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_NUMERIC_SEGMENT = re.compile(r"^\d+$")


def normalize_endpoint(path: str) -> str:
    """Collapse path-parameter segments so rate-limit buckets stay bounded."""
    path = redact_capability_path(path)
    segments = [
        "{id}" if _UUID_SEGMENT.match(segment) or _NUMERIC_SEGMENT.match(segment) else segment
        for segment in path.split("/")
    ]
    return "/".join(segments)


def _login_failure_endpoint(email: str | None, *, anonymous_scope: str | None = None) -> str:
    """Build a bounded, non-identifying bucket for one normalized account."""
    subject = email.strip().lower() if email else f"anonymous:{anonymous_scope or 'login'}"
    email_digest = hashlib.sha256(subject.encode("utf-8")).hexdigest()
    return f"/api/v1/auth/login/{email_digest}"


async def get_login_failure_status(
    ip: str,
    email: str | None,
    db: AsyncSession | None = None,
    *,
    anonymous_scope: str | None = None,
) -> RateLimitResult:
    """Read the failed-login budget for one client and account."""
    return await rate_limiter.get_rate_limit_status(
        ip=ip,
        endpoint=_login_failure_endpoint(email, anonymous_scope=anonymous_scope),
        limit_type="login_attempts",
        db=db,
    )


async def record_login_failure(
    ip: str,
    email: str | None,
    db: AsyncSession | None = None,
    *,
    anonymous_scope: str | None = None,
) -> RateLimitResult:
    """Durably consume one failed-login attempt for a client and account."""
    return await rate_limiter.check_rate_limit(
        ip=ip,
        endpoint=_login_failure_endpoint(email, anonymous_scope=anonymous_scope),
        limit_type="login_attempts",
        db=db,
    )


@lru_cache(maxsize=32)
def _parse_trusted_proxy_networks(cidr_config: str) -> tuple:
    """Parse trusted proxy CIDR config into networks."""
    networks = []
    for cidr in (cidr.strip() for cidr in cidr_config.split(",") if cidr.strip()):
        try:
            networks.append(ip_network(cidr, strict=False))
        except ValueError:
            logger.warning("Ignoring invalid TRUSTED_PROXY_CIDRS entry")
    return tuple(networks)


def _normalize_ip_candidate(value: str | None) -> str | None:
    """Normalize a potential IP value to canonical string form."""
    if value is None:
        return None

    candidate = value.strip().strip('"')
    if not candidate or candidate.lower() == "unknown":
        return None

    # Accept RFC7239-like values when passed through by upstream components.
    if candidate.lower().startswith("for="):
        candidate = candidate[4:].strip().strip('"')

    # Handle bracketed IPv6 with optional port, e.g. [2001:db8::1]:443.
    if candidate.startswith("[") and "]" in candidate:
        candidate = candidate[1 : candidate.index("]")]

    # Handle IPv4 host:port values.
    if candidate.count(":") == 1 and "." in candidate:
        host, _, port = candidate.partition(":")
        if port.isdigit():
            candidate = host

    try:
        return str(ip_address(candidate))
    except ValueError:
        return None


def _is_trusted_proxy_ip(client_ip: str) -> bool:
    """Check whether an IP belongs to trusted proxy CIDRs."""
    trusted_networks = _parse_trusted_proxy_networks(settings.TRUSTED_PROXY_CIDRS)
    if not trusted_networks:
        return False

    try:
        client_addr = ip_address(client_ip)
    except ValueError:
        return False

    return any(client_addr in network for network in trusted_networks)


def _extract_forwarded_chain(forwarded_for: str | None) -> list[str]:
    """Extract valid IPs from X-Forwarded-For preserving order."""
    if not forwarded_for:
        return []

    ips: list[str] = []
    for raw in forwarded_for.split(","):
        normalized = _normalize_ip_candidate(raw)
        if normalized:
            ips.append(normalized)
    return ips


def _resolve_ip_from_forwarded_chain(forwarded_chain: list[str], socket_ip: str) -> str | None:
    """Resolve client IP from forwarded chain using trusted-proxy boundaries."""
    if not forwarded_chain:
        return None

    full_chain = [*forwarded_chain, socket_ip]

    # Walk right-to-left and return the first non-trusted hop.
    for hop_ip in reversed(full_chain):
        if not _is_trusted_proxy_ip(hop_ip):
            return hop_ip

    # If all hops are trusted, keep the original left-most client candidate.
    return forwarded_chain[0]


def get_client_ip(request) -> str:
    """Extract client IP with trusted-proxy validation for forwarding headers."""
    socket_host = None
    if hasattr(request, "client") and request.client and request.client.host:
        socket_host = request.client.host.strip()

    if not socket_host:
        return "unknown"

    socket_ip = _normalize_ip_candidate(socket_host)
    if socket_ip is None:
        # Preserve existing behaviour for non-IP client hosts (e.g. some test clients).
        return socket_host

    # Never trust forwarding headers unless the immediate peer is a trusted proxy.
    if not _is_trusted_proxy_ip(socket_ip):
        return socket_ip

    forwarded_chain = _extract_forwarded_chain(request.headers.get("X-Forwarded-For"))
    resolved_forwarded_ip = _resolve_ip_from_forwarded_chain(forwarded_chain, socket_ip)
    if resolved_forwarded_ip:
        return resolved_forwarded_ip

    real_ip = _normalize_ip_candidate(request.headers.get("X-Real-IP"))
    if real_ip:
        return real_ip

    # Trusted proxy source but no valid forwarding header.
    return socket_ip


# Rate Limiting Decorators and Dependencies


def rate_limit_response_details(
    result: "RateLimitResult",
    *,
    limit_type: str,
) -> dict[str, int | str | None]:
    """Build the stable public details for one rejected rate-limit bucket."""
    return {
        "limit": result.limit,
        "remaining": max(0, result.limit - result.attempts),
        "reset": int(result.reset_time.timestamp()),
        "retry_after": result.retry_after,
        "type": limit_type,
    }


def build_rate_limit_error(
    result: "RateLimitResult",
    *,
    limit_type: str,
) -> RateLimitError:
    """Build the RFC-7807 RateLimitError (body + headers) for a blocked result."""
    details = rate_limit_response_details(result, limit_type=limit_type)
    return RateLimitError(
        message=f"Rate limit exceeded. Try again in {result.retry_after} seconds.",
        retry_after=result.retry_after,
        limit=result.limit,
        details={"rate_limit": details},
        headers={
            "X-RateLimit-Limit": str(result.limit),
            "X-RateLimit-Remaining": str(details["remaining"]),
            "X-RateLimit-Reset": str(int(result.reset_time.timestamp())),
            "Retry-After": str(result.retry_after) if result.retry_after else None,
        },
    )


async def enforce_rate_limit(
    *,
    subject_ip: str,
    endpoint: str,
    custom_limit: int,
    custom_window: int,
    limit_type: str = "requests_per_minute",
) -> None:
    """Apply one explicit fail-closed rate limit outside a generic dependency."""
    result = await rate_limiter.check_rate_limit(
        ip=subject_ip,
        endpoint=endpoint,
        limit_type=limit_type,
        custom_limit=custom_limit,
        custom_window=custom_window,
    )
    if not result.allowed:
        raise build_rate_limit_error(result, limit_type=limit_type)


def require_rate_limit(
    limit_type: str = "requests_per_minute",
    custom_limit: int | None = None,
    custom_window: int | None = None,
):
    """
    FastAPI dependency for rate limiting.

    Usage:
        @app.get("/api/v1/some-endpoint")
        async def endpoint(request: Request, _: None = Depends(require_rate_limit("login_attempts"))):
            pass
    """

    async def dependency(request: Request):
        client_ip = get_client_ip(request)
        endpoint = normalize_endpoint(request.url.path)

        result = await rate_limiter.check_rate_limit(
            ip=client_ip,
            endpoint=endpoint,
            limit_type=limit_type,
            custom_limit=custom_limit,
            custom_window=custom_window,
        )

        if not result.allowed:
            raise build_rate_limit_error(result, limit_type=limit_type)

        return  # Dependency satisfied

    return dependency
