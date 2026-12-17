import json
import socket

from spe_control import ControlServer


def talk(port, payload):
    with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
        s.sendall(payload)
        return s.makefile("rb").readline()


def test_request_reply_and_non_json_is_dropped():
    seen = []

    def handler(req):
        seen.append(req)
        return {"ok": True}

    server = ControlServer(0, handler)
    try:
        assert json.loads(talk(server.port, b'{"cmd": "status"}\n')) == {"ok": True}
        assert talk(server.port, b'POST / HTTP/1.1\r\n\r\n{"cmd": "reg"}\n') == b""
        assert seen == [{"cmd": "status"}]
    finally:
        server.close()
