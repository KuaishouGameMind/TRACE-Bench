"""Request-level ContextVar: pass request_id through async context without function signature params."""

from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")