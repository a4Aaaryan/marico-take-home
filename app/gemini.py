"""Small Gemini REST transport; no SDK retries, secret logging or remote state."""
import os
import re
from time import monotonic, perf_counter

import httpx
from app.providers import CloudAgent, ProviderUnavailable


class GeminiAgent(CloudAgent):
    name = 'gemini_agent'
    provider = 'gemini'

    def generate(self, contents, tools, system):
        if monotonic() < self.unavailable_until:
            raise ProviderUnavailable('GEMINI_COOLDOWN')
        key = os.environ.get('GEMINI_API_KEY')
        if not key:
            raise ProviderUnavailable('GEMINI_KEY_MISSING')
        if not re.fullmatch(r'gemini-[a-zA-Z0-9.\-]+', self.settings.model):
            raise ProviderUnavailable('INVALID_MODEL')
        started = perf_counter(); metrics=None
        try:
            from app.turn_execution import checkpoint
            checkpoint()
            from app.latency import request_shape
            payload={'systemInstruction': {'parts': [{'text': system}]},
                     'contents': contents, 'tools': [{'functionDeclarations': tools}],
                     'toolConfig': {'functionCallingConfig': {'mode': 'ANY'}},
                     'generationConfig': {'maxOutputTokens': self.settings.max_output_tokens,
                                          'thinkingConfig': {'thinkingLevel': 'low'}}}
            metrics={'model':self.settings.model,'tokens':{},'status':'failed',**request_shape(payload,system,contents,tools)}
            response = self.client.post(
                f'https://generativelanguage.googleapis.com/v1beta/models/{self.settings.model}:generateContent',
                headers={'x-goog-api-key': key},
                json=payload,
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
            metrics['tokens']={k:v for k,v in body.get('usageMetadata',{}).items() if type(v) is int}
            candidates = body.get('candidates', [])
            metrics['completion_status']=candidates[0].get('finishReason') if candidates else None
            if not candidates or candidates[0].get('finishReason') not in {None, 'STOP'}:
                raise ProviderUnavailable('GEMINI_INCOMPLETE_RESPONSE')
            content = candidates[0]['content']
            if not content.get('parts'):
                raise ProviderUnavailable('GEMINI_EMPTY_RESPONSE')
            # Return every part unchanged: Gemini thought signatures must survive
            # the function-result continuation, even though they are never spoken.
            return content, {**metrics,'status':'completed',
                'model': self.settings.model, 'seconds': round(perf_counter() - started, 3),
                'reported_model': body.get('modelVersion') if isinstance(body.get('modelVersion'), str) else None,
                'tokens': {k: v for k, v in body.get('usageMetadata', {}).items()
                           if isinstance(v, int) and not isinstance(v, bool)},
            }
        except (httpx.HTTPError, ValueError, KeyError, TypeError, ProviderUnavailable) as exc:
            details = dict(exc.details) if isinstance(exc, ProviderUnavailable) else {}
            self.unavailable_until = monotonic() + max(self.settings.cooldown_seconds,
                                                       min(details.get('retry_after_seconds', 0), 600))
            code = exc.code if isinstance(exc, ProviderUnavailable) else type(exc).__name__
            if metrics is not None:
                details['request_usage']={**metrics,'status':'failed','error':code,
                    'seconds':round(perf_counter()-started,6),'possibly_billable':True}
            raise ProviderUnavailable(code, details) from None
