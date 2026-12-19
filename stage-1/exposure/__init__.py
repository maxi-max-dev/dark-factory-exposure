"""Exposure: the backend that tracks what an organization's deployments run, what they
are exposed to, and what to patch.

Stage 1 builds the foundation: the HTTP service, the error envelope, the validation
layer, the day rules, the caller model and `POST /_test/reset`.
"""
