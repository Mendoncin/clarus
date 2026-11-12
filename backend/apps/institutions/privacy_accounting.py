"""Historical v4 accounting validation; new v4 reservations permanently retired.

Persisted ratios and profiles retain their original meaning. D-N1(a) does not
recalculate, refund, reset or migrate any historical budget.
"""

from fractions import Fraction

from .privacy import profile_from_dict


def validate_release(release):
    """Verify persisted accounting, never manufacture or repair missing evidence."""
    if release is None or release.month.day != 1:
        raise ValueError("Missing or invalid Analytics accounting")
    if release.legacy:
        if (
            release.charge_ratio != "unknown"
            or release.profile
            or release.profile_digest
        ):
            raise ValueError("Invalid legacy Analytics accounting")
        return
    profile = profile_from_dict(release.profile)
    try:
        charge = Fraction(release.charge_ratio)
    except (ValueError, TypeError, ZeroDivisionError):
        raise ValueError("Invalid Analytics privacy charge") from None
    if release.profile_digest != profile.fingerprint or charge != profile.release_ratio:
        raise ValueError("Invalid Analytics privacy charge")


def reserve_release(*, institution_id, month):
    """D-N1(a): the lower-level v4 budget writer is permanently retired too.

    The external guard cannot consume a v4 intent without this reservation.
    Historical validation/accounting above remains unchanged.
    """
    return None
