"""
Signal Dashboard — a live web page that shows the latest BUY/SELL signal.

Can run in two modes:
  1. LOCAL  — imported by the bot and started as a background thread
  2. HOSTED — deployed to Render.com (or any cloud) as a standalone app

The bot pushes signals via POST /signal with an API key.
Visitors see a live-updating page at GET /.

Signals are saved to a JSON file so history survives server restarts.
"""

import json
import os
import threading
import logging
from datetime import datetime, timedelta

from flask import Flask, request, jsonify

log = logging.getLogger(__name__)

API_KEY = os.environ.get("DASHBOARD_API_KEY", "change-me-to-something-secret")

HISTORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "signals.json")
HISTORY_LOCK = threading.Lock()

_latest = {
    "direction": None,
    "time": None,
    "history": [],
}


def _load_history():
    """Load signal history from disk."""
    if not os.path.isfile(HISTORY_FILE):
        return
    try:
        with open(HISTORY_FILE, "r") as f:
            data = json.load(f)
        _latest["history"] = data.get("history", [])
        if _latest["history"]:
            _latest["direction"] = _latest["history"][0]["direction"]
            _latest["time"] = _latest["history"][0]["time"]
    except Exception as e:
        log.warning(f"Could not load history: {e}")


def _save_history():
    """Save signal history to disk."""
    try:
        with open(HISTORY_FILE, "w") as f:
            json.dump({"history": _latest["history"]}, f)
    except Exception as e:
        log.warning(f"Could not save history: {e}")


def _prune_old_signals(days=7):
    """Remove signals older than N days."""
    cutoff = datetime.now() - timedelta(days=days)
    _latest["history"] = [
        s for s in _latest["history"]
        if datetime.strptime(s["time"], "%Y-%m-%d %H:%M:%S") > cutoff
    ]


# Load saved history on startup
_load_history()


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
  .filter-bar {
    margin: 10px 20px 0;
    display: flex;
    gap: 8px;
  }
  .filter-btn {
    padding: 6px 16px;
    border-radius: 8px;
    border: 1px solid #333;
    background: #1a1a2e;
    color: #888;
    cursor: pointer;
    font-size: 0.8rem;
    transition: all 0.2s;
  }
  .filter-btn:hover { border-color: #555; color: #ccc; }
  .filter-btn.active { border-color: #00cc00; color: #00cc00; background: #0a2e0a; }
  .history {
    width: 100%;
    max-width: 500px;
    margin: 15px 20px 40px;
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
  .history-empty {
    color: #444;
    font-size: 0.85rem;
    padding: 20px 14px;
    text-align: center;
  }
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

  <div class="filter-bar">
    <button class="filter-btn active" data-hours="24">24h</button>
    <button class="filter-btn" data-hours="48">48h</button>
    <button class="filter-btn" data-hours="168">7d</button>
    <button class="filter-btn" data-hours="0">All</button>
  </div>

  <div class="history">
    <h2>Signal History</h2>
    <div id="history-list"></div>
  </div>

  <script>
    let filterHours = 24;
    let allHistory = [];

    function toLocal(utcStr) {
      const d = new Date(utcStr.replace(" ", "T") + "Z");
      const pad = n => String(n).padStart(2, "0");
      return d.getFullYear() + "-" + pad(d.getMonth()+1) + "-" + pad(d.getDate())
           + " " + pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds());
    }

    document.querySelectorAll(".filter-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".filter-btn").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        filterHours = parseInt(btn.dataset.hours);
        renderHistory();
      });
    });

    function renderHistory() {
      const list = document.getElementById("history-list");
      list.innerHTML = "";
      const now = new Date();
      const filtered = filterHours === 0 ? allHistory : allHistory.filter(h => {
        const t = new Date(h.time.replace(" ", "T") + "Z");
        return (now - t) < filterHours * 3600 * 1000;
      });
      if (filtered.length === 0) {
        list.innerHTML = '<div class="history-empty">No signals in this period</div>';
        return;
      }
      filtered.forEach(h => {
        const item = document.createElement("div");
        item.className = "history-item";
        const cls = h.direction.toLowerCase();
        item.innerHTML = '<span class="dir ' + cls + '">' + h.direction + '</span>'
                       + '<span class="time">' + toLocal(h.time) + '</span>';
        list.appendChild(item);
      });
    }

    async function poll() {
      try {
        const res = await fetch("/latest");
        const data = await res.json();
        const card = document.getElementById("card");
        const dir = document.getElementById("direction");
        const time = document.getElementById("time");

        if (data.direction) {
          const cls = data.direction.toLowerCase();
          card.className = "signal-card " + cls;
          dir.textContent = data.direction;
          time.textContent = toLocal(data.time);
        } else {
          card.className = "signal-card waiting";
          dir.textContent = "WAITING FOR SIGNAL";
          time.textContent = "";
        }

        allHistory = data.history || [];
        renderHistory();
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

        with HISTORY_LOCK:
            _latest["direction"] = direction
            _latest["time"] = now
            _latest["history"].insert(0, {"direction": direction, "time": now})
            _prune_old_signals(days=7)
            _save_history()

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
