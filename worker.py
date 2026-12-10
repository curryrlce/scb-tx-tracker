"""Cloudflare Workers entrypoint for the SCB tracker API."""

from workers import asgi

from backend.app.workers_app import app

Default = asgi.entrypoint(app)
