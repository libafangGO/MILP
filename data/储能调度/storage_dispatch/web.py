from __future__ import annotations

import json

from flask import Flask, jsonify, render_template, request

from .scheduler import build_dispatch_case


def create_app() -> Flask:
    app = Flask(__name__, template_folder="templates")

    @app.route("/")
    def index():
        seed_text = request.args.get("seed", "7")
        tariff = request.args.get("tariff", "hangzhou")
        try:
            seed = int(seed_text)
        except ValueError:
            seed = 7
        case = build_dispatch_case(seed=seed, tariff_key=tariff)
        return render_template(
            "index.html",
            data_json=json.dumps(case, ensure_ascii=False),
        )

    @app.post("/api/recompute")
    def recompute():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "请求体必须是JSON对象。"}), 400

        seed = payload.get("seed", 7)
        tariff = payload.get("tariff", "hangzhou")
        try:
            seed = int(seed)
        except (TypeError, ValueError):
            return jsonify({"error": "seed必须是整数。"}), 400

        try:
            case = build_dispatch_case(
                seed=seed,
                tariff_key=str(tariff),
                load_da_override=payload.get("load_da"),
                pv_da_override=payload.get("pv_da"),
                load_actual_override=payload.get("load_actual"),
                pv_actual_override=payload.get("pv_actual"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        return jsonify(case)

    return app
