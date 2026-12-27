"""HTTP layer: GET /api/<endpoint> returns JSON, POST /api/<action> starts an action.

The server has no data sources or commands of its own. The caller gives them as functions,
so that tests can use fakes.
"""

import json
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

Endpoint = Callable[[], object]
Action = Callable[[], None]


def collect(parts: dict[str, Endpoint]) -> dict:
    """Call each part. A part that fails gives {"error": ...}, and the other parts still show."""
    result = {}
    for name, part in parts.items():
        try:
            result[name] = part()
        except Exception as error:  # noqa: BLE001 - the error goes into the reply
            result[name] = {"error": str(error)}
    return result


def make_server(address: tuple[str, int], endpoints: dict[str, Endpoint],
                actions: dict[str, Action]) -> ThreadingHTTPServer:
    """Make a server that is not started yet. Port 0 gives a free port."""

    class Handler(BaseHTTPRequestHandler):
        def _name(self) -> str | None:
            parts = self.path.split("?", 1)[0].split("/")
            if len(parts) == 3 and parts[0] == "" and parts[1] == "api" and parts[2]:
                return parts[2]
            return None

        def _reply(self, status: HTTPStatus, body: object) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            self.wfile.flush()

        def _route(self, own: dict, other: dict) -> object | None:
            """Return the handler for this path, or None after an error reply."""
            name = self._name()
            if name in own:
                return own[name]
            if name in other:
                self._reply(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method not allowed"})
            else:
                self._reply(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return None

        def do_GET(self) -> None:
            endpoint = self._route(endpoints, actions)
            if endpoint is None:
                return
            try:
                body = endpoint()
            except Exception as error:  # noqa: BLE001 - the error goes into the reply
                self._reply(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(error)})
                return
            self._reply(HTTPStatus.OK, body)

        def do_POST(self) -> None:
            action = self._route(actions, endpoints)
            if action is None:
                return
            # Send the reply first: after a reboot or shutdown starts, the reply can be lost.
            self._reply(HTTPStatus.ACCEPTED, {"accepted": self._name()})
            self.close_connection = True
            action()

    return ThreadingHTTPServer(address, Handler)
