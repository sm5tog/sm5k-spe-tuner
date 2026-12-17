"""spe_control.py - local control interface for the tuner: one JSON object per line on 127.0.0.1.

One responsibility: receive requests and return the answers. The handler decides what a request does; it is given
the request and returns a dict. A connection that sends anything else than a JSON object is closed at once.
"""

import json
import socket
import threading

MAX_LINE = 4096


class ControlServer:
    def __init__(self, port, handler):
        """Raises OSError if the port is taken. handler(request) -> dict, called on a server thread."""
        self._handler = handler
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self._sock.bind(("127.0.0.1", port))
            self._sock.listen(4)
        except OSError:
            self._sock.close()
            raise
        self.port = self._sock.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def close(self):
        self._sock.close()

    def _accept(self):
        while True:
            try:
                conn, _addr = self._sock.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        buf = b""
        with conn:
            conn.settimeout(30.0)
            try:
                while True:
                    chunk = conn.recv(1024)
                    if not chunk:
                        return
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        request = json.loads(line.decode("utf-8"))
                        if not isinstance(request, dict):
                            return
                        conn.sendall(json.dumps(self._handler(request)).encode("utf-8") + b"\n")
                    if len(buf) > MAX_LINE:
                        return
            except (OSError, ValueError):
                return
