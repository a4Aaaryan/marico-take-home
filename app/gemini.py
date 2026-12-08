"""Small Gemini REST transport; no SDK retries, secret logging or remote state."""
import os
import re
from time import monotonic, perf_counter

import httpx


class ProviderUnavailable(RuntimeError):
    def __init__(self, code, details=None):
        self.code = code
        self.details = details or {}
        super().__init__(code)


class GeminiAgent:
    name = 'gemini_agent'

    def __init__(self, settings, *, fallback=None, client=None):
        self.settings = settings
        self.fallback = fallback
        self.client = client or httpx.Client(
            timeout=httpx.Timeout(connect=5, read=settings.timeout_seconds, write=10, pool=5),
            trust_env=False, follow_redirects=False,
        )
        self.unavailable_until = 0

    def generate(self, contents, tools, system):
        if monotonic() < self.unavailable_until:
            raise ProviderUnavailable('GEMINI_COOLDOWN')
        key = os.environ.get('GEMINI_API_KEY')
        if not key:
            raise ProviderUnavailable('GEMINI_KEY_MISSING')
        if not re.fullmatch(r'gemini-[a-zA-Z0-9.\-]+', self.settings.model):
            raise ProviderUnavailable('INVALID_MODEL')
        started = perf_counter()
        try:
            response = self.client.post(
                f'https://generativelanguage.googleapis.com/v1beta/models/{self.settings.model}:generateContent',
                headers={'x-goog-api-key': key},
                json={'systemInstruction': {'parts': [{'text': system}]},
                      'contents': contents, 'tools': [{'functionDeclarations': tools}],
                      'toolConfig': {'functionCallingConfig': {'mode': 'AUTO'}},
                      'generationConfig': {'maxOutputTokens': self.settings.max_output_tokens,
                                           'thinkingConfig': {'thinkingLevel': 'low'}}},
            )
            if response.status_code != 200:
                details = {}
                try:
                    error = response.json().get('error', {})
                    if error.get('status') in {'RESOURCE_EXHAUSTED', 'UNAVAILABLE', 'PERMISSION_DENIED', 'INVALID_ARGUMENT'}:
                        details['status'] = error['status']
                    for item in error.get('details', []):
                        if item.get('@type', '').endswith('RetryInfo'):
                            delay = item.get('retryDelay', '')
                            if re.fullmatch(r'\d+(?:\.\d+)?s', delay):
                                details['retry_after_seconds'] = float(delay[:-1])
                        if item.get('@type', '').endswith('QuotaFailure'):
                            details['quotas'] = [{k: v for k, v in violation.items()
                                                 if k in {'quotaMetric', 'quotaId', 'quotaValue'}}
                                                for violation in item.get('violations', [])]
                except (ValueError, TypeError, AttributeError):
                    pass
                raise ProviderUnavailable(f'GEMINI_HTTP_{response.status_code}', details)
            body = response.json()
            candidates = body.get('candidates', [])
            if not candidates or candidates[0].get('finishReason') not in {None, 'STOP'}:
                raise ProviderUnavailable('GEMINI_INCOMPLETE_RESPONSE')
            content = candidates[0]['content']
            if not content.get('parts'):
                raise ProviderUnavailable('GEMINI_EMPTY_RESPONSE')
            # Return every part unchanged: Gemini thought signatures must survive
            # the function-result continuation, even though they are never spoken.
            return content, {
                'model': self.settings.model, 'seconds': round(perf_counter() - started, 3),
                'reported_model': body.get('modelVersion') if isinstance(body.get('modelVersion'), str) else None,
                'tokens': {k: v for k, v in body.get('usageMetadata', {}).items()
                           if isinstance(v, int) and not isinstance(v, bool)},
            }
        except (httpx.HTTPError, ValueError, KeyError, TypeError, ProviderUnavailable) as exc:
            details = exc.details if isinstance(exc, ProviderUnavailable) else {}
            self.unavailable_until = monotonic() + max(self.settings.cooldown_seconds,
                                                       min(details.get('retry_after_seconds', 0), 600))
            code = exc.code if isinstance(exc, ProviderUnavailable) else type(exc).__name__
            raise ProviderUnavailable(code, details) from None

    # The legacy local route remains a visible fallback, never a retry of tools.
    def decide(self, text, context):
        if self.fallback is None:
            raise ProviderUnavailable('NO_LOCAL_FALLBACK')
        return self.fallback.decide(text, context)

    def phrase(self, text, context, response):
        return self.fallback.phrase(text, context, response)
