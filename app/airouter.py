"""AIRouter model selection; no automatic model switching or paid retries."""
from app.chat_transport import ChatCompletionsAgent


MODELS = {'gemini': 'google/gemini-3.8-flash', 'luna': 'openai/gpt-6-luna', 'oss': 'openai/gpt-oss-120b'}


def model_id(value):
    selected = MODELS.get(value, value)
    if selected not in MODELS.values():
        raise ValueError('Choose gemini, luna, oss or one of their exact catalogue IDs')
    return selected


class AIRouterAgent(ChatCompletionsAgent):
    name = 'airouter_agent'
    provider = 'airouter'
    key_variable = 'AIROUTER_API_KEY'
    endpoint = 'https://api.airouter.in/v1/chat/completions'

    def parameters(self):
        # Gemini's compatibility endpoint also maps this to its thinking level.
        # An output cap alone does not reduce reasoning and can leave no action.
        if self.settings.reasoning_effort:
            return {'reasoning_effort': self.settings.reasoning_effort}
        return {}
