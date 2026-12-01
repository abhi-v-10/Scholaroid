# Vercel host configuration

The host configuration includes `scholaroid-drab.vercel.app` and automatically
adds the exact domains supplied by `VERCEL_URL`, `VERCEL_BRANCH_URL`, and
`VERCEL_PROJECT_PRODUCTION_URL`. These domains are also trusted HTTPS origins for
CSRF checks. Host validation stays enabled; unrelated Vercel projects are rejected.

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
