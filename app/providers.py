"""Shared cloud transport policy; business authority lives in the controller."""
import httpx


class ProviderUnavailable(RuntimeError):
    def __init__(self, code, details=None):
        self.code = code
        self.details = details or {}
        super().__init__(code)


class CloudAgent:
    def __init__(self, settings, *, fallback=None, client=None):
        self.settings = settings
        self.fallback = fallback
        self.client = client or httpx.Client(
            timeout=httpx.Timeout(connect=5, read=settings.timeout_seconds, write=10, pool=5),
            trust_env=False, follow_redirects=False,
        )
        self.unavailable_until = 0

    def decide(self, text, context):
        if self.fallback is None:
            raise ProviderUnavailable('NO_LOCAL_FALLBACK')
        return self.fallback.decide(text, context)

    def phrase(self, text, context, response):
        return self.fallback.phrase(text, context, response)
