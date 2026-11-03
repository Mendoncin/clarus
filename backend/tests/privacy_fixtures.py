"""Illustrative TEST ONLY parameters: neither approved nor installed in settings.

These also drive the reproducible utility experiment; they are not a proposal
for binding release values. Epsilon is derived from the exact q values.
"""


def test_profile():
    return {
        "mechanism": "conversation-geometric-v1",
        "reporting_version": "synthetic-review-only-1",
        "c_messages": 20,
        "c_assistant": 10,
        "q": {
            "conversations": [9, 10],
            "messages": [199, 200],
            "assistant": [99, 100],
            "fallback": [99, 100],
            "topics": [9, 10],
        },
        "release_limit_ratio": [2, 1],
        "cumulative_limit_ratio": [1000, 1],
    }
