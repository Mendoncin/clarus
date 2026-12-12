"""Content-free technical reports for the HTTP demonstration."""

from django.core.exceptions import BadRequest, SuspiciousOperation
from django.views.debug import ExceptionReporter


class DemoExceptionReporter(ExceptionReporter):
    def get_traceback_data(self):
        # Free-form exception chains, settings, request data and locals can all
        # contain credentials, including transformed values and derived URLs.
        bad_request = self.exc_type and issubclass(
            self.exc_type, (BadRequest, SuspiciousOperation)
        )
        return {
            "message": (
                "Requisição inválida na demonstração."
                if bad_request
                else "Falha técnica na demonstração."
            )
        }

    def get_traceback_text(self):
        return self.get_traceback_data()["message"] + "\n"

    def get_traceback_html(self):
        return (
            '<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
            "<title>Erro da demonstração</title>"
            f"<h1>{self.get_traceback_data()['message']}</h1></html>"
        )


def demo_not_found(request, exception):
    from django.http import HttpResponseNotFound

    return HttpResponseNotFound("Página não encontrada na demonstração.")


def demo_csrf_failure(request, reason=""):
    from django.http import HttpResponseForbidden

    return HttpResponseForbidden("A verificação CSRF recusou a requisição.")
