"""Shared model/service validation; comments never leave the storage boundary."""

import unicodedata

from django.core.exceptions import ValidationError


def validate_feedback(rating, comment):
    if not isinstance(rating, str) or rating not in ("positive", "negative"):
        raise ValidationError({"rating": "Choose positive or negative."})
    if not isinstance(comment, str):
        raise ValidationError({"comment": "A string is required."})
    if any(
        unicodedata.category(char) in ("Cc", "Cs") and char not in "\n\t"
        for char in comment
    ):
        raise ValidationError({"comment": "Control characters are not permitted."})
    comment = comment.strip()
    if len(comment) > 1000:
        raise ValidationError({"comment": "At most 1000 characters are allowed."})
    return comment
