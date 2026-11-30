"""Redact bearer activation URLs from Django's normal HTTP request logs.

Reverse-proxy/APM/access logs must independently redact this route in deployment.
The token is never a structured API response or a persisted invitation record.
"""

import logging
import re

INVITATION_PATH = re.compile(r"(/acesso/)[^/\s?]+/[^/\s?]+/")


class RedactInvitationURL(logging.Filter):
    def filter(self, record):
        # Resolve lazy formatting once; preserve logging metadata/exception behavior.
        try:
            record.msg = INVITATION_PATH.sub(
                r"\1[redigido]/[redigido]/", record.getMessage()
            )
        except Exception:
            # A malformed logging argument must not break a request or expose
            # the original argument through a secondary handler.
            record.msg = "[redigido]"
        record.args = ()
        return True
