"""P3 loopback WSGI/host surfaces; no replacement of application services."""

import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from wsgiref.simple_server import WSGIRequestHandler, make_server

from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.core.handlers.wsgi import WSGIHandler
from django.db import connections


@contextmanager
def browser_servers(world):
    """Bind first, then publish exact capabilities; close only these objects."""
    from apps.conversations.models import Message, WidgetSession

    requests = []
    app = StaticFilesHandler(WSGIHandler())

    def application(environ, start_response):
        if environ["PATH_INFO"] == "/__bk023__/stats/":
            payload = json.dumps(
                {
                    "messages": Message.objects.count(),
                    "sessions": WidgetSession.objects.count(),
                    "generations": sum(c["kind"] == "generation" for c in world.calls),
                }
            ).encode()
            start_response("200 OK", [("Content-Type", "application/json")])
            connections.close_all()
            return [payload]

        def observed(status, headers, exc_info=None):
            requests.append(
                {
                    "method": environ["REQUEST_METHOD"],
                    "path": environ["PATH_INFO"],
                    "status": int(status[:3]),
                    "csp": dict(headers).get("Content-Security-Policy"),
                    "request_id": dict(headers).get("X-Request-ID"),
                }
            )
            return start_response(status, headers, exc_info)

        return app(environ, observed)

    class Quiet(WSGIRequestHandler):
        def log_message(self, *args):
            pass

    wsgi = make_server("127.0.0.1", 0, application, handler_class=Quiet)
    base = f"http://localhost:{wsgi.server_port}"

    class Host(BaseHTTPRequestHandler):
        def do_GET(self):
            csp = (
                "default-src 'none'; style-src 'unsafe-inline'; "
                f"script-src {base if self.server.kind != 'script-denied' else chr(39) + 'none' + chr(39)}; "
                f"frame-src {base}; connect-src 'none'; base-uri 'none'; object-src 'none'"
            )
            html = (
                "<!doctype html><html><head><meta charset=utf-8>"
                "<style>*{color:magenta!important;font-size:42px!important}"
                "button{display:none!important}iframe{border:20px solid red}</style>"
                "</head><body><h1>Synthetic external host</h1>"
                f'<script src="{base}/static/widget/loader.js" '
                f'data-assistant="{world.a.assistants[0].public_id}" async></script>'
                "</body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", csp)
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, *args):
            pass

    hosts, threads = [], []
    try:
        for kind in ("allowed", "script-denied", "ancestor-denied"):
            host = ThreadingHTTPServer(("127.0.0.1", 0), Host)
            host.kind = kind
            hosts.append(host)
        origins = [f"http://127.0.0.1:{h.server_port}" for h in hosts]
        # Publication uses the existing institutional admin API/validator.
        response = world.a.api.patch(
            f"/api/assistants/{world.a.assistants[0].pk}/",
            {"widget_enabled": True, "widget_allowed_origins": origins[:2]},
            format="json",
        )
        assert response.status_code == 200, response.data
        for server in [wsgi, *hosts]:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            threads.append((server, thread))
        yield {
            "base": base,
            "allowed": origins[0],
            "scriptDenied": origins[1],
            "ancestorDenied": origins[2],
            "publicId": str(world.a.assistants[0].public_id),
            "requests": requests,
        }
    finally:
        for server, thread in threads:
            server.shutdown()
            thread.join(timeout=5)
            assert not thread.is_alive(), "ENV WSGI/host cleanup deadline"
        for server in [wsgi, *hosts]:
            server.server_close()
