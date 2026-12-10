# Security notes

- Keep `.env`, notification text, and real account details out of Git. `.env` is ignored by `.gitignore`.
- `SUPABASE_KEY` stays on the backend and must never be embedded in frontend files.
- Use separate, strong secrets for `WEBHOOK_SECRET` and `DASHBOARD_PASSWORD`.
- MacroDroid sends `WEBHOOK_SECRET` as `X-Webhook-Secret`; browser requests use Dashboard Basic Auth. Do not reuse the same value.
- Dashboard endpoints fail closed with HTTP 503 until `DASHBOARD_USERNAME` and `DASHBOARD_PASSWORD` are configured.
- Keep the API bound to localhost when using a tunnel. Do not expose the development server directly to the public Internet.
- The current app is single-user and has no Supabase Auth/RLS. Do not share it with other users until per-user ownership and row-level security are implemented.
- If a secret is exposed, rotate it in the provider and update local configuration.
