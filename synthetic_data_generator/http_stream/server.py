import errno
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .config import StreamConfig
from .engine import build_event_maker
from .pacing import pace

PORT_BUSY_ERRORS = {errno.EADDRINUSE, 10048, 10013}
CLIENT_GONE = (ConnectionError, TimeoutError, OSError)


class PortInUseError(Exception):
    pass


class _HttpServer(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = False


class _Handler(BaseHTTPRequestHandler):
    timeout = 10

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/events":
            self._stream_events()
        elif path == "/health":
            self._send_json(200, {"status": "ok"})
        else:
            self._send_json(404, {"error": "not found"})

    def _stream_events(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Connection", "close")
        self.end_headers()
        self.server.stream.send_events(self.wfile.write)

    def _send_json(self, status: int, body: dict):
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


class StreamServer:
    def __init__(self, config: StreamConfig, seed: int):
        self._config = config
        self._seed = seed
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.events_sent = 0
        self.clients_served = 0
        self._httpd = self._bind()
        self._httpd.stream = self

    @property
    def host(self) -> str:
        return self._config.server.host

    @property
    def port(self) -> int:
        return self._httpd.server_address[1]

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/events"

    def serve(self) -> None:
        thread = threading.Thread(
            target=self._httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        thread.start()
        try:
            self._stop.wait(self._config.duration)
        except KeyboardInterrupt:
            pass
        finally:
            self._stop.set()
            self._httpd.shutdown()
            self._httpd.server_close()

    def send_events(self, write) -> None:
        make_event = build_event_maker(self._config, self._seed)
        sent = 0
        try:
            for index in pace(self._config.events, self._config.rate, None):
                if self._stop.is_set():
                    break
                line = json.dumps(make_event(index), separators=(",", ":")) + "\n"
                write(line.encode("utf-8"))
                sent += 1
        except CLIENT_GONE:
            pass
        finally:
            self._finish_client(sent)

    def _finish_client(self, sent: int) -> None:
        with self._lock:
            self.events_sent += sent
            self.clients_served += 1
            limit = self._config.stop_after_clients
            if limit is not None and self.clients_served >= limit:
                self._stop.set()

    def _bind(self) -> _HttpServer:
        server = self._config.server
        try:
            return _HttpServer((server.host, server.port or 0), _Handler)
        except OSError as error:
            if server.port is not None and error.errno in PORT_BUSY_ERRORS:
                raise PortInUseError(
                    f"port {server.port} is already in use on {server.host}"
                ) from None
            raise
