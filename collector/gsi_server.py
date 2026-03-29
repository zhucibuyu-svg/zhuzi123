from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

from flask import Flask, jsonify, request


@dataclass
class GSIData:
    payload: dict[str, Any]
    received_at_ns: int


class GSIReceiver:
    def __init__(self, host: str = "127.0.0.1", port: int = 5000, token: str | None = None) -> None:
        """初始化 GSI 接收器
        
        Args:
            host: 服务器主机地址
            port: 服务器端口，默认 5000，与 gamestate_integration_reactbot.cfg 配置一致
            token: 可选的认证 token
        """
        self.host = host
        self.port = port
        self.token = token

        self._latest = GSIData(payload={}, received_at_ns=0)
        self._lock = threading.Lock()

        self.app = Flask("gsi_receiver")
        self._setup_routes()

        self._thread: threading.Thread | None = None

    def _setup_routes(self) -> None:
        @self.app.post("/")
        def ingest() -> tuple[str, int] | tuple[dict[str, str], int]:
            payload = request.get_json(silent=True)
            if not isinstance(payload, dict):
                return {"error": "无效的 JSON"}, 400

            if self.token:
                auth = payload.get("auth", {})
                if auth.get("token") != self.token:
                    return {"error": "无效的 token"}, 401

            with self._lock:
                self._latest = GSIData(payload=payload, received_at_ns=time.time_ns())
            return "成功", 200

        @self.app.get("/health")
        def health() -> tuple[dict[str, str], int]:
            return jsonify({"status": "正常"}), 200

    def start(self) -> None:
        if self._thread is not None:
            return

        def _run() -> None:
            self.app.run(host=self.host, port=self.port, debug=False, use_reloader=False)

        self._thread = threading.Thread(target=_run, daemon=True)
        self._thread.start()

    def latest(self) -> GSIData:
        with self._lock:
            return GSIData(payload=dict(self._latest.payload), received_at_ns=self._latest.received_at_ns)

    def stop(self) -> None:
        if self._thread:
            # Flask 服务器无法优雅停止，只能通过线程终止
            self._thread.join(timeout=1.0)
            self._thread = None
