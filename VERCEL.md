# Vercel host configuration

The host configuration allows all `*.vercel.app` deployment URLs using Django's
`.vercel.app` host pattern, including `scholaroid-lms.vercel.app`. This works even
when Vercel's system environment variables are unavailable or `ALLOWED_HOSTS` is
already set. Domains outside Vercel still require explicit configuration.

The exact domains supplied by `VERCEL_URL`, `VERCEL_BRANCH_URL`, and
`VERCEL_PROJECT_PRODUCTION_URL` are also added as allowed hosts and trusted HTTPS
origins for CSRF checks. Cross-origin CSRF trust is not extended to all Vercel
projects; normal same-origin form submissions remain supported.

In the Vercel project settings, enable **Automatically expose System Environment
Variables** so deployment and branch URLs are available. Add any additional custom
domains to the comma-separated `ALLOWED_HOSTS` and their `https://` origins to
`CSRF_TRUSTED_ORIGINS`.

Set `DEBUG=False`, a strong `SECRET_KEY`, and a managed PostgreSQL `DATABASE_URL`
in Vercel's environment variables, then redeploy. `DATABASE_URL` is required when
debug mode is off. Do not use the local SQLite file for persistent serverless data.
Vercel environment variables take precedence over `.env` values, including `DEBUG`.

References:

- [Vercel system environment variables](https://vercel.com/docs/environment-variables/system-environment-variables)
- [Django deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)
