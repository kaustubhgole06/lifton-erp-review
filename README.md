# Lifton ERP private review

This repository contains the deployable React and Django review service. Use fictitious data only. No production approval is implied. All seven unresolved decision gates remain in effect.

Deploy the main branch using Dockerfile.review on Render with the free web instance and a dedicated Neon database named lifton_review. Serve the SPA and API on the same HTTPS origin. Never commit connection strings, password hashes, private reviewer sheets, local source databases or Android keys. Required encrypted service variables are SECRET_KEY, DATABASE_URL and REVIEW_PASSWORD_HASHES for first initialization only. The database URL must point to the dedicated direct Neon endpoint. Use separate credentials per environment. Keep RENDER_EXTERNAL_HOSTNAME managed by the service.

Startup migrates and bootstraps an empty database once. Existing users and review records survive deployments. Remove the bootstrap variable after initialization. Health checks use /healthz. Check the response at /api/v1/auth/state before logging in. Documents are held in access-controlled database fields. Restore or branch Neon before a risky migration. Use the last compatible commit for rollback. Rolling back code does not roll back the database.

Run only trusted code on main. Restrict repository and hosting access, avoid sharing administrator credentials, and retire reviewers at the end of the review. Password recovery is handled by the authorized administrator during this review. This build does not send mail, post payments, authorize dispatch, enable GPS or override approvals.
