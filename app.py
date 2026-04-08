"""
Signal Dashboard — a live web page that shows the latest BUY/SELL signal.

Can run in two modes:
  1. LOCAL  — imported by the bot and started as a background thread
  2. HOSTED — deployed to Render.com (or any cloud) as a standalone app

The bot pushes signals via POST /signal with an API key.
Visitors see a live-updating page at GET /.
"""

import os
import threading
import logging
from datetime import datetime

from flask import Flask, request, jsonify

log = logging.getLogger(__name__)

# API key protects the POST /signal endpoint so only your bot can push signals.
# Set via environment variable on the hosted version, or defaults to this value locally.
API_KEY = os.environ.get("DASHBOARD_API_KEY", "change-me-to-something-secret")

_latest = {
    "direction": None,
    "time": None,
    "history": [],
}

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Signal Dashboard</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    background: #0a0a0f;
    color: #e0e0e0;
    min-height: 100vh;
    display: flex;
    flex-direction: column;
    align-items: center;
  }
  .header {
    padding: 30px 20px 10px;
    text-align: center;
  }
  .header h1 {
    font-size: 1.4rem;
    font-weight: 600;
    color: #888;
    letter-spacing: 2px;
    text-transform: uppercase;
  }
  .signal-card {
    margin: 30px 20px;
    padding: 50px 80px;
    border-radius: 16px;
    text-align: center;
    transition: all 0.4s ease;
    min-width: 320px;
  }
  .signal-card.buy {
    background: linear-gradient(135deg, #0a2e0a, #0d3d0d);
    border: 2px solid #00cc00;
    box-shadow: 0 0 40px rgba(0, 204, 0, 0.15);
  }
  .signal-card.sell {
    background: linear-gradient(135deg, #2e0a0a, #3d0d0d);
    border: 2px solid #ff0066;
    box-shadow: 0 0 40px rgba(255, 0, 102, 0.15);
  }
  .signal-card.waiting {
    background: linear-gradient(135deg, #1a1a2e, #16213e);
    border: 2px solid #333;
  }
  .signal-direction {
    font-size: 4rem;
    font-weight: 800;
    letter-spacing: 6px;
  }
  .buy .signal-direction { color: #00ff00; }
  .sell .signal-direction { color: #ff006a; }
  .waiting .signal-direction { color: #555; font-size: 2rem; }
  .signal-time {
    margin-top: 12px;
    font-size: 1.1rem;
    color: #888;
  }
  .status-dot {
    display: inline-block;
    width: 8px; height: 8px;
    border-radius: 50%;
    background: #00cc00;
    margin-right: 6px;
    animation: pulse 2s infinite;
  }
  @keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.3; }
  }
  .live-badge {
    margin-top: 20px;
    font-size: 0.85rem;
    color: #666;
  }
  .history {
    width: 100%;
    max-width: 500px;
    margin: 10px 20px 40px;
  }
  .history h2 {
    font-size: 0.9rem;
    color: #555;
    text-transform: uppercase;
    letter-spacing: 1px;
    margin-bottom: 12px;
    padding-left: 4px;
  }
  .history-item {
    display: flex;
    justify-content: space-between;
    padding: 10px 14px;
    border-bottom: 1px solid #1a1a2e;
    font-size: 0.9rem;
  }
  .history-item .dir {
    font-weight: 700;
    letter-spacing: 1px;
  }
  .history-item .dir.buy { color: #00ff00; }
  .history-item .dir.sell { color: #ff006a; }
  .history-item .time { color: #666; }
</style>
</head>
<body>
  <div class="header">
    <h1>Signal Dashboard</h1>
  </div>

  <div id="card" class="signal-card waiting">
    <div id="direction" class="signal-direction">WAITING FOR SIGNAL</div>
    <div id="time" class="signal-time"></div>
    <div class="live-badge"><span class="status-dot"></span>Live</div>
  </div>

  <div class="history">
    <h2>Signal History</h2>
    <div id="history-list"></div>
  </div>

  <script>
    async function poll() {
      try {
        const res = await fetch("/latest");
        const data = await res.json();
        const card = document.getElementById("card");
        const dir = document.getElementById("direction");
        const time = document.getElementById("time");
        const list = document.getElementById("history-list");

        if (data.direction) {
          const cls = data.direction.toLowerCase();
          card.className = "signal-card " + cls;
          dir.textContent = data.direction;
          time.textContent = data.time;
        } else {
          card.className = "signal-card waiting";
          dir.textContent = "WAITING FOR SIGNAL";
          time.textContent = "";
        }

        list.innerHTML = "";
        if (data.history) {
          data.history.forEach(h => {
            const item = document.createElement("div");
            item.className = "history-item";
            const cls = h.direction.toLowerCase();
            item.innerHTML = '<span class="dir ' + cls + '">' + h.direction + '</span>'
                           + '<span class="time">' + h.time + '</span>';
            list.appendChild(item);
          });
        }
      } catch(e) {}
    }

    poll();
    setInterval(poll, 2000);
  </script>
</body>
</html>"""


def create_app():
    """Create the Flask app (used by both local and hosted modes)."""
    app = Flask(__name__)

    wz_log = logging.getLogger("werkzeug")
    wz_log.setLevel(logging.ERROR)

    @app.route("/")
    def index():
        return DASHBOARD_HTML, 200, {"Content-Type": "text/html"}

    @app.route("/latest", methods=["GET"])
    def latest():
        return jsonify(_latest)

    @app.route("/signal", methods=["POST"])
    def receive_signal():
        # Verify API key
        key = request.headers.get("X-API-Key", "")
        if key != API_KEY:
            return jsonify({"status": "error", "message": "unauthorized"}), 401

        data = request.get_json(silent=True)
        if not data or "signal" not in data:
            return jsonify({"status": "error"}), 400
        direction = data["signal"].upper().strip()
        if direction not in ("BUY", "SELL"):
            return jsonify({"status": "ignored"}), 200
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _latest["direction"] = direction
        _latest["time"] = now
        _latest["history"].insert(0, {"direction": direction, "time": now})
        _latest["history"] = _latest["history"][:50]
        log.info(f"Dashboard updated: {direction} at {now}")
        return jsonify({"status": "ok"}), 200

    return app


def start_dashboard(port: int = 5050):
    """Start the signal dashboard in a background daemon thread (local mode)."""
    app = create_app()
    thread = threading.Thread(
        target=lambda: app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False),
        daemon=True,
        name="signal-dashboard",
    )
    thread.start()
    log.info(f"Signal dashboard running on http://localhost:{port}")


# Hosted mode: Render / Gunicorn will use this
app = create_app()

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    port = int(os.environ.get("PORT", 5050))
    print(f"Starting dashboard on http://localhost:{port}")
    app.run(host="0.0.0.0", port=port)
