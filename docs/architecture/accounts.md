# Accounts — institutional administration

BK-003 ownership, staff constraints, admin/member roles, TokenAuthentication before
SessionAuthentication and active-Institution checks remain unchanged. Django Admin
continues internal/global. BK-018 adds strict institution-scoped User operations
in `apps/accounts/institution_views.py`, with serializers and transaction services
in the same domain. Ownership and role constraints are unchanged. Security
migration `accounts.0002_user_session_revocation_id` adds one nullable, noneditable
UUID to User; no new model/table is introduced. Active legacy accounts keep NULL
and their existing session/invitation hashes. Already inactive accounts receive a
revocation ID so reactivation cannot revive pre-upgrade sessions or invitations.

Every lookup starts from `User.objects.filter(institution_id=request.user.institution_id)`.
Foreign IDs are 404. Creating users sets an unusable password and derives ownership;
unknown/authority fields are rejected. Updating role/activation locks Institution,
rechecks the current actor, locks/reloads target and protects the last usable admin.
Deactivation removes Tokens and rotates the durable UUID in the same transaction.
Django session authentication hashes (including secret fallbacks) bind to this UUID;
reactivation never restores the old value. This covers Chat, Panel and DRF sessions,
including a stale login saved after revocation. A request authenticated before
commit may finish; later requests cannot authenticate with its old hash. Unrelated
Users, usable passwords and histories are preserved. The internal AccountAdmin
also locks/reloads User when saving changes, revokes credentials on deactivation
and preserves the current marker/read-only password against stale form saves.
It retains its global operator authority and never locks Institution after User.
Token issuance locks/reloads
User and compares current security state after password verification. No DB lock
spans network operations. Database sessions alone cannot prevent a stale login
from inserting a new session after a targeted deletion; the UUID closes that race.

Purpose-specific stateless email invitations support only first access, using
Django MAILERS and SetPasswordForm. Redemption rechecks eligibility/token under a
User row lock. The dedicated token binds to the same durable UUID, in addition to
Django password/last_login/email/timestamp and institutional state. Old invitations
and confirmation proofs never revive after deactivation/reactivation; an eligible
account can receive a fresh invitation. No plaintext invitation is persisted or
returned to administrators.
There is no password reset/impersonation endpoint for existing credentials.

See [the administration guide](../institutional-administration.md) for exact
contracts, email configuration, failure behavior, limitations and recovery.
