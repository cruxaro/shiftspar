import hmac
import json
import secrets

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from pydantic import ValidationError

from .demo import scenario
from .domain import DomainError, Maintenance, Plan, capacity, decode


def app_for(workspace, access, secret):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=secret,
        TRUSTED_HOSTS=["127.0.0.1"],
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_HTTPONLY=True,
        MAX_CONTENT_LENGTH=32768,
        MAX_FORM_MEMORY_SIZE=32768,
    )

    @app.before_request
    def prepare():
        if request.routing_exception:
            raise request.routing_exception
        g.authorized = session.get("authorized", False)
        if request.method == "POST":
            token = session.get("csrf")
            if not token or not hmac.compare_digest(
                token.encode(), request.form.get("csrf", "").encode()
            ):
                abort(403)
        if request.endpoint not in ("login", "static") and not g.authorized:
            return redirect(url_for("login"))
        return None

    @app.context_processor
    def context():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(24)
        return {"csrf": session["csrf"]}

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        return response

    @app.errorhandler(DomainError)
    @app.errorhandler(ValidationError)
    @app.errorhandler(ValueError)
    def invalid(err):
        return render_template("message.html", error=str(err)[:1000]), 422

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            if not hmac.compare_digest(request.form.get("token", "").encode(), access.encode()):
                return render_template("login.html", error=True), 401
            session.clear()
            session["authorized"] = True
            return redirect(url_for("index"), 303)
        return render_template("login.html", error=False)

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"), 303)

    @app.get("/")
    def index():
        historical = request.args.get("minute")
        layout, states, at = workspace.snapshot(int(historical) if historical else None)
        caps = {asset.id: capacity(asset, states[asset.id]) for asset in layout.assets}
        return render_template(
            "index.html", layout=layout, states=states, caps=caps, minute=at, historical=historical
        )

    @app.route("/equipment/<asset>", methods=["GET", "POST"])
    def equipment(asset):
        if request.method == "POST":
            workspace.maintenance(
                Maintenance(
                    asset=asset,
                    minute=int(request.form["minute"]),
                    minutes=int(request.form["duration"]),
                    note=request.form["note"],
                )
            )
            flash("Simulation maintenance history updated.")
            return redirect(url_for("equipment", asset=asset), 303)
        item, recent, history = workspace.equipment(asset)
        return render_template("equipment.html", item=item, recent=recent, history=history)

    @app.route("/scenarios", methods=["GET", "POST"])
    def scenarios():
        layout, _states, minute = workspace.snapshot()
        if request.method == "POST":
            if request.form.get("mode") == "quick":
                horizon = int(request.form["horizon"])
                if not 1 <= horizon <= 24:
                    raise DomainError("choose a horizon from one to 24 minutes")
                data = scenario(minute).model_dump(mode="json")
                data.update(title=request.form["title"], horizon=horizon, crew=[1] * horizon)
                asset = request.form.get("outage", "")
                if asset:
                    data["outages"] = [
                        {
                            "asset": asset,
                            "start": int(request.form["start"]),
                            "stop": int(request.form["stop"]),
                        }
                    ]
                revision = Plan.model_validate(data)
            else:
                revision = Plan.model_validate(decode(request.form["scenario"]))
            ref, _out = workspace.evaluate(revision)
            return redirect(url_for("scenario_view", ref=ref), 303)
        data = scenario(minute).model_dump(mode="json")
        data["title"] = f"{layout.title} planning run"
        return render_template(
            "scenarios.html",
            rows=workspace.scenarios(),
            sample=json.dumps(data, indent=2),
            assets=layout.assets,
        )

    @app.get("/scenarios/<ref>")
    def scenario_view(ref):
        return render_template(
            "scenario.html",
            row=workspace.scenario(ref),
            ceiling=workspace.layout().material_per_minute,
        )

    @app.post("/scenarios/<ref>/replay")
    def replay(ref):
        flash("Scenario replay matched." if workspace.replay(ref) else "Scenario replay differed.")
        return redirect(url_for("scenario_view", ref=ref), 303)

    @app.get("/compare")
    def compare():
        before, after = request.args.get("before", ""), request.args.get("after", "")
        pair = None
        if before and after:
            a, b = workspace.scenario(before), workspace.scenario(after)
            pair = [a, b]
        return render_template(
            "compare.html", rows=workspace.scenarios(), before=before, after=after, pair=pair
        )

    return app
