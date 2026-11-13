"""Sequential CLI-only provider accounting; production services remain unchanged."""

from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from types import SimpleNamespace
from unittest.mock import patch

import openai


class BudgetExceeded(RuntimeError):
    pass


class ProviderFailure(RuntimeError):
    def __init__(self, outcome, transient=False):
        self.outcome = outcome
        self.transient = transient
        super().__init__(outcome)


def classify_provider(error):
    status = getattr(error, "status_code", None)
    if status in (401, 403):
        return ProviderFailure("infra_auth")
    if isinstance(error, openai.APITimeoutError) or status == 408:
        return ProviderFailure("infra_timeout", True)
    if status == 429:
        return ProviderFailure("infra_rate_limited", True)
    if (
        isinstance(error, openai.APIConnectionError)
        or status in (409,)
        or (status is not None and 500 <= status < 600)
    ):
        return ProviderFailure("infra_provider_unavailable", True)
    return ProviderFailure("infra_provider_unavailable")


def text_bound(text):
    """UTF-8 bytes, not characters/4. An estimate, never billed-token telemetry."""
    if not isinstance(text, str):
        raise ValueError("Only explicit text inputs can be bounded")
    return len(text.encode("utf-8"))


def estimate_request(kind, params):
    # Deliberately generous framing allowance per request, not a run ceiling.
    if kind == "embeddings":
        texts = params["input"]
        if not isinstance(texts, list) or not texts:
            raise ValueError("Explicit text embedding batch required")
        return sum(text_bound(t) + 32 for t in texts) + 1024
    output = params.get("max_output_tokens")
    if type(output) is not int or output <= 0:
        raise ValueError("Generation requires an explicit output bound")
    return (
        text_bound(params["input"])
        + text_bound(params.get("instructions", ""))
        + output
        + 1024
    )


@dataclass
class TokenBudget:
    maximum: int
    charged: int = 0
    denied: int = 0
    halted: bool = False
    category: str = "query_embeddings"
    calls: list = field(default_factory=list)
    refused: list = field(default_factory=list)

    def __post_init__(self):
        if type(self.maximum) is not int or self.maximum <= 0:
            raise ValueError("--max-tokens must be an explicit positive integer")

    def reserve(self, kind, params):
        estimate = estimate_request(kind, params)
        if self.halted or self.charged + estimate > self.maximum:
            self.denied += 1
            self.refused.append(
                {
                    "kind": self.category if kind == "embeddings" else "generation",
                    "model": params["model"],
                    "estimated": estimate,
                    "available": 0
                    if self.halted
                    else max(0, self.maximum - self.charged),
                    "halted": self.halted,
                }
            )
            raise BudgetExceeded(
                "Insufficient estimated token budget before provider call"
            )
        entry = {
            "kind": self.category if kind == "embeddings" else "generation",
            "model_configured": params["model"],
            "reserved": estimate,
            "estimated": estimate,
            "observed": None,
            "charged": estimate,
            "status": "attempted",
        }
        self.calls.append(entry)
        self.charged += estimate
        return entry

    def reconcile(self, entry, response):
        usage = getattr(response, "usage", None)
        names = (
            ("prompt_tokens", "total_tokens")
            if entry["kind"] != "generation"
            else ("input_tokens", "output_tokens", "total_tokens")
        )
        counters = {name: getattr(usage, name, None) for name in names}
        reliable = all(type(n) is int and n >= 0 for n in counters.values())
        if reliable:
            reliable = (
                counters["prompt_tokens"] == counters["total_tokens"]
                if "prompt_tokens" in counters
                else counters["input_tokens"] + counters["output_tokens"]
                == counters["total_tokens"]
            )
        model = getattr(response, "model", None)
        entry["model_observed"] = model if isinstance(model, str) else None
        entry["status"] = "completed"
        if reliable:
            entry["observed"] = counters
            total = counters["total_tokens"]
            self.charged += total - entry["charged"]
            entry["charged"] = total
            if total > entry["reserved"]:
                # Estimate was insufficient: never allow another provider call.
                self.halted = True
                entry["status"] = "estimate_exceeded"
                raise BudgetExceeded("Provider usage exceeded conservative estimate")
        else:
            entry["status"] = "usage_unavailable_reservation_retained"

    def as_dict(self):
        return {
            **asdict(self),
            "remaining_estimated": 0
            if self.halted
            else max(0, self.maximum - self.charged),
            "observed_total": sum(
                c["observed"]["total_tokens"] for c in self.calls if c["observed"]
            ),
            "unmeasured_reserved": sum(
                c["charged"] for c in self.calls if c["observed"] is None
            ),
            "policy": "UTF-8 byte estimate + framing + explicit output ceiling; ambiguous failures retain reservation; no absolute billed-token guarantee",
        }


@contextmanager
def provider_accounting(budget, *, before_call=None):
    """Scope limited to the single-threaded management command, restored on exit.

    Each actual SDK create is reserved independently, including service batches.
    Raw exceptions are classified before production embeddings erase status codes.
    This is not installed on web workers or exposed through an API.
    """
    original = openai.OpenAI

    class AccountedClient:
        def __init__(self, **kwargs):
            if kwargs.get("max_retries") != 0:
                raise ValueError("SDK retries must remain disabled")
            self.client = original(**kwargs)
            self.embeddings = SimpleNamespace(create=self.embedding)
            self.responses = SimpleNamespace(create=self.generation)

        def __enter__(self):
            self.endpoint_client = self.client.__enter__()
            return self

        def __exit__(self, *args):
            return self.client.__exit__(*args)

        def call(self, kind, **params):
            if before_call is not None:
                before_call()
            entry = budget.reserve(kind, params)
            try:
                endpoint = getattr(self.endpoint_client, kind)
                response = endpoint.create(**params)
                budget.reconcile(entry, response)
                return response
            except openai.OpenAIError as error:
                failure = classify_provider(error)
                entry["status"] = failure.outcome
                raise failure from None
            except BaseException:
                if entry["status"] == "attempted":
                    entry["status"] = "ambiguous_failure_reservation_retained"
                raise

        def embedding(self, **params):
            return self.call("embeddings", **params)

        def generation(self, **params):
            return self.call("responses", **params)

    with patch.object(openai, "OpenAI", AccountedClient):
        yield
