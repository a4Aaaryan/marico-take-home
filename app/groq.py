"""Groq transport using the shared chat-completions protocol."""
from app.chat_transport import ChatCompletionsAgent, chat_messages, json_schema


class GroqAgent(ChatCompletionsAgent):
    name = 'groq_agent'
    provider = 'groq'
    key_variable = 'GROQ_API_KEY'
    endpoint = 'https://api.groq.com/openai/v1/chat/completions'

    def parameters(self):
        return {'reasoning_effort': 'low', 'include_reasoning': False} if self.settings.model.startswith('openai/gpt-oss-') else {}
