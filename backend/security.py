"""Bank-scoped analyst login and signed sessions for the local FinShield service."""
from dataclasses import dataclass
import base64
import binascii
from datetime import datetime, timezone
import hmac
import json
import os
from pathlib import Path
import secrets
import time

from fastapi import Header, HTTPException

from scoring import BANKS


# These short passcodes are for the local college demonstration only. They stay
# in the backend module; the browser receives a signed, expiring session token.
DEMO_PASSWORDS = ("aurora-demo", "borealis-demo", "cobalt-demo")
SESSION_TTL_SECONDS = 12 * 60 * 60
SESSION_SECRET_PATH = Path(__file__).with_name(".finshield-session-secret")


@dataclass(frozen=True)
class Analyst:
    role: str
    bank_index: int
    bank: str
    identity: str


@dataclass(frozen=True)
class CentralAdmin:
    role: str
    identity: str


def _credentials(index):
    slug = BANKS[index].split()[0].upper()
    password = os.environ.get(f"FINSHIELD_{slug}_ANALYST_PASSWORD", "").strip() or DEMO_PASSWORDS[index]
    identity = os.environ.get(f"FINSHIELD_{slug}_ANALYST_ID", "").strip() or f"{BANKS[index].split()[0]} Demo Analyst"
    return password, identity


def _secret():
    configured = os.environ.get("FINSHIELD_SESSION_SECRET", "").strip()
    if configured:
        return configured.encode("utf-8")
    try:
        return SESSION_SECRET_PATH.read_bytes()
    except FileNotFoundError:
        generated = secrets.token_bytes(32)
        try:
            with SESSION_SECRET_PATH.open("xb") as secret_file:
                secret_file.write(generated)
            return generated
        except FileExistsError:
            return SESSION_SECRET_PATH.read_bytes()


def _encode(payload):
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")


def _decode(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _issue_session(role, index=None):
    expires = int(time.time()) + SESSION_TTL_SECONDS
    claims = {"role": role, "exp": expires}
    if index is not None:
        claims["bank"] = index
    payload = _encode(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    signature = _encode(hmac.new(_secret(), payload.encode("ascii"), "sha256").digest())
    return f"{payload}.{signature}", expires


def login(bank, password):
    index = next((i for i, name in enumerate(BANKS) if name.split()[0].lower() == bank.lower()), None)
    if index is None:
        raise HTTPException(401, "Invalid bank credentials.")
    expected, identity = _credentials(index)
    if not hmac.compare_digest(expected, password):
        raise HTTPException(401, "Invalid bank credentials.")
    session_token, expires = _issue_session("bank_analyst", index)
    return Analyst("bank_analyst", index, BANKS[index], identity), session_token, expires


def admin_login(password):
    expected = os.environ.get("FINSHIELD_CENTRAL_ADMIN_PASSWORD", "central-demo").strip()
    identity = os.environ.get("FINSHIELD_CENTRAL_ADMIN_ID", "FinShield Central Admin").strip()
    if not hmac.compare_digest(expected, password):
        raise HTTPException(401, "Invalid central admin passcode.")
    session_token, expires = _issue_session("central_admin")
    return CentralAdmin("central_admin", identity), session_token, expires


def _principal(authorization):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Sign in to FinShield to continue.", headers={"WWW-Authenticate": "Bearer"})
    token = authorization[7:].strip()
    try:
        encoded, signature = token.split(".", 1)
        expected = _encode(hmac.new(_secret(), encoded.encode("ascii"), "sha256").digest())
        if not hmac.compare_digest(expected, signature):
            raise ValueError("bad signature")
        data = json.loads(_decode(encoded))
        role, expires = data["role"], int(data["exp"])
        if role == "bank_analyst":
            index = int(data["bank"])
            if not 0 <= index < len(BANKS):
                raise ValueError("bad bank")
        elif role != "central_admin":
            raise ValueError("bad role")
    except (ValueError, KeyError, TypeError, json.JSONDecodeError, UnicodeDecodeError, binascii.Error):
        raise HTTPException(401, "Invalid FinShield session. Please sign in again.", headers={"WWW-Authenticate": "Bearer"}) from None
    if expires <= int(time.time()):
        raise HTTPException(401, "Your FinShield session has expired. Please sign in again.", headers={"WWW-Authenticate": "Bearer"})
    if role == "central_admin":
        return CentralAdmin(role, os.environ.get("FINSHIELD_CENTRAL_ADMIN_ID", "FinShield Central Admin").strip())
    _, identity = _credentials(index)
    return Analyst(role, index, BANKS[index], identity)


def require_analyst(authorization: str | None = Header(default=None)):
    user = _principal(authorization)
    if user.role != "bank_analyst":
        raise HTTPException(403, "This page requires a bank analyst account.")
    return user


def require_admin(authorization: str | None = Header(default=None)):
    user = _principal(authorization)
    if user.role != "central_admin":
        raise HTTPException(403, "This page requires a central admin account.")
    return user


def require_bank_or_admin(authorization: str | None = Header(default=None)):
    return _principal(authorization)
