"""TLS client for the ephemeral ingress fixture."""

import http.client
import ssl

import django
from django.contrib.auth import get_user_model
from django.test import Client

context = ssl.create_default_context(cafile="/tmp/ingress.crt")


def request(method, path, *, headers=None, body=None):
    connection = http.client.HTTPSConnection("clarus.test", context=context, timeout=15)
    connection.request(method, path, body=body, headers=headers or {})
    response = connection.getresponse()
    status, headers, content = response.status, response.headers, response.read()
    connection.close()
    return status, headers, content


assert (
    request(
        "GET",
        "/health/",
        headers={"X-Forwarded-Proto": "http", "X-Forwarded-Host": "invalid.test"},
    )[0]
    == 200
)
assert request("GET", "/admin/")[0] == 403
assert request("GET", "/%61dmin/")[0] == 403
assert request("GET", "/admin")[0] == 403
assert request("GET", "/chat/")[0] == 302
status, headers, content = request("GET", "/static/widget/loader.js")
assert status == 200 and headers["X-Content-Type-Options"] == "nosniff" and content
public_id = "11111111-1111-4111-8111-111111111111"
assert request("GET", f"/widget/{public_id}/")[0] == 200
assert request("POST", f"/api/widget/{public_id}/sessions/")[0] == 201
for n in range(1, 20):
    assert (
        request(
            "POST",
            f"/api/widget/{public_id}/sessions/",
            headers={"X-Forwarded-For": f"203.0.113.{n}"},
        )[0]
        == 201
    )
assert (
    request(
        "POST",
        f"/api/widget/{public_id}/sessions/",
        headers={"X-Forwarded-For": "203.0.113.99"},
    )[0]
    == 429
)
assert request("POST", "/login/", headers={"Content-Length": "23068673"})[0] == 413
django.setup()
user = get_user_model().objects.create_user(email="chat@clarus.test")
client = Client()
client.force_login(user)
assert (
    request(
        "GET",
        "/chat/",
        headers={"Cookie": "sessionid=" + client.cookies["sessionid"].value},
    )[0]
    == 200
)
print(
    "TLS, proxy scheme, XFF spoofing, Admin, body limit, Chat redirect and session, static and Widget session passed"
)
