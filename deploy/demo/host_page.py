"""External page that embeds the widget. Standard library only, no Clarus code."""

import json
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from demo_origins import ORIGIN

STATE = Path("/state/demo-state.json")
TITLES = {"universidade": "Universidade Aurora", "empresa": "Empresa Horizonte"}
PAGE = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<title>{title}</title><style>body{{font:18px system-ui;max-width:42rem;margin:4rem auto;padding:0 1rem}}</style>
</head><body><h1>{title}</h1>{body}</body></html>"""


def render(path):
    """Return the page for a known path, or None."""
    if path == "/":
        links = "".join(
            f'<li><a href="/{key}/">{escape(title)}</a></li>'
            for key, title in TITLES.items()
        )
        return PAGE.format(
            title="Sites fictícios da demonstração",
            body=f"<p>Cada página externa incorpora o Widget de uma instituição.</p><ul>{links}</ul>",
        )
    key = path.strip("/")
    if key not in TITLES or path != f"/{key}/":
        return None
    public_id = json.loads(STATE.read_text())[f"{key}/assistant"]["public_id"]
    return PAGE.format(
        title=escape(TITLES[key]),
        body="<p>Página externa fictícia. O botão do Chat fica no canto inferior direito.</p>"
        '<p><a href="/">Outros sites</a></p>'
        f'<script src="{ORIGIN}/static/widget/loader.js" '
        f'data-assistant="{escape(public_id)}" async></script>',
    )


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        page = render(self.path)
        body = (page or "Página não encontrada.").encode()
        self.send_response(200 if page else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
