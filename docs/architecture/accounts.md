# Accounts — institutional administration

BK-003 ownership, staff constraints, admin/member roles, TokenAuthentication before
SessionAuthentication and active-Institution checks remain unchanged. Django Admin
continues internal/global. BK-018 adds strict institution-scoped User operations
in `apps/accounts/institution_views.py`, with serializers and transaction services
in the same domain. No models, ownership fields or migrations change.

Every lookup starts from `User.objects.filter(institution_id=request.user.institution_id)`.
Foreign IDs are 404. Creating users sets an unusable password and derives ownership;
unknown/authority fields are rejected. Updating role/activation locks Institution,
rechecks the current actor, locks/reloads target and protects the last usable admin.
Deactivation removes Tokens and retains history; Django rejects inactive sessions.

Purpose-specific stateless email invitations support only first access, using
Django MAILERS and SetPasswordForm. Redemption rechecks eligibility/token under a
User row lock. No plaintext invitation is persisted or returned to administrators.
There is no password reset/impersonation endpoint for existing credentials.

See [the administration guide](../institutional-administration.md) for exact
contracts, email configuration, failure behavior, limitations and recovery.
