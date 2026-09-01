"""Login, logout, invitation acceptance, password reset."""
from __future__ import annotations

from flask import (
    Blueprint, current_app, g, redirect, render_template, request, url_for,
)

from webapp import security
from webapp.services import users as user_service

bp = Blueprint("auth", __name__, url_prefix="/auth")

GENERIC_LOGIN_ERROR = "That email and password combination did not work."


def _provider():
    return current_app.extensions["email_provider"]


def _base_url() -> str:
    return request.url_root.rstrip("/")


@bp.get("/login")
def login():
    if g.current_user:
        return redirect(_home_for(g.current_user))
    return render_template("auth/login.html",
                           next=security.safe_next(request.args.get("next")))


@bp.post("/login")
def login_post():
    email = request.form.get("email", "")
    password = request.form.get("password", "")
    user = user_service.authenticate(g.db, email, password)
    if user is None:
        return render_template(
            "auth/login.html", error=GENERIC_LOGIN_ERROR,
            next=security.safe_next(request.form.get("next"))), 401
    security.login_user(user)
    target = security.safe_next(request.form.get("next"))
    return redirect(target or _home_for(user))


@bp.post("/logout")
def logout():
    security.logout_user()
    return redirect(url_for("auth.login"))


def _home_for(user) -> str:
    return url_for("pages.dashboard" if user.role == "admin" else "portal.home")


# --- invitation acceptance (email verification + set password) ---------------

@bp.get("/accept/<token>")
def accept(token: str):
    user = security.peek_token(g.db, token, "invite")
    if user is None:
        return render_template("auth/link_invalid.html"), 400
    return render_template("auth/set_password.html",
                           action=url_for("auth.accept_post", token=token),
                           email=user.email, title="Set your password")


@bp.post("/accept/<token>")
def accept_post(token: str):
    password = request.form.get("password", "")
    confirm = request.form.get("confirm", "")
    if password != confirm:
        user = security.peek_token(g.db, token, "invite")
        if user is None:
            return render_template("auth/link_invalid.html"), 400
        return render_template(
            "auth/set_password.html", error="Passwords do not match.",
            action=url_for("auth.accept_post", token=token),
            email=user.email, title="Set your password")
    try:
        user = user_service.accept_invitation(g.db, token, password)
    except user_service.UserError as exc:
        peek = security.peek_token(g.db, token, "invite")
        if peek is None:
            return render_template("auth/link_invalid.html"), 400
        return render_template(
            "auth/set_password.html", error=str(exc),
            action=url_for("auth.accept_post", token=token),
            email=peek.email, title="Set your password")
    if user is None:
        return render_template("auth/link_invalid.html"), 400
    security.login_user(user)
    return redirect(_home_for(user))


# --- password reset ----------------------------------------------------------

@bp.get("/forgot")
def forgot():
    return render_template("auth/forgot.html")


@bp.post("/forgot")
def forgot_post():
    email = request.form.get("email", "")
    user_service.start_password_reset(
        g.db, _provider(), email=email, base_url=_base_url())
    # Same response whether or not the account exists (no enumeration).
    return render_template("auth/forgot_sent.html")


@bp.get("/reset/<token>")
def reset(token: str):
    user = security.peek_token(g.db, token, "reset")
    if user is None:
        return render_template("auth/link_invalid.html"), 400
    return render_template("auth/set_password.html",
                           action=url_for("auth.reset_post", token=token),
                           email=user.email, title="Choose a new password")


@bp.post("/reset/<token>")
def reset_post(token: str):
    password = request.form.get("password", "")
    confirm = request.form.get("confirm", "")
    if password != confirm:
        user = security.peek_token(g.db, token, "reset")
        if user is None:
            return render_template("auth/link_invalid.html"), 400
        return render_template(
            "auth/set_password.html", error="Passwords do not match.",
            action=url_for("auth.reset_post", token=token),
            email=user.email, title="Choose a new password")
    try:
        user = user_service.complete_password_reset(g.db, token, password)
    except user_service.UserError as exc:
        peek = security.peek_token(g.db, token, "reset")
        if peek is None:
            return render_template("auth/link_invalid.html"), 400
        return render_template(
            "auth/set_password.html", error=str(exc),
            action=url_for("auth.reset_post", token=token),
            email=peek.email, title="Choose a new password")
    if user is None:
        return render_template("auth/link_invalid.html"), 400
    return render_template("auth/reset_done.html")
