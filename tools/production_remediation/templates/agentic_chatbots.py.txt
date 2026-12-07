"""A model client must be configured before any response can be generated.

Model output cannot be treated as a security audit or readiness attestation.
"""


class AgenticChatbotOrchestrator:
    def __init__(self, provider: str = "gemini", *, model_client=None):
        self.provider = provider
        self.model_client = model_client
        self.session_history: list[dict[str, str]] = []

    def dispatch_prompt(self, user_prompt: str, role: str = "SecurityAuditor") -> dict:
        if self.model_client is None:
            raise RuntimeError("No model client is configured; no audit or token-use result exists")
        if not isinstance(user_prompt, str) or not user_prompt.strip():
            raise ValueError("A nonempty prompt is required")
        response = self.model_client.generate(user_prompt, role=role)
        if not isinstance(response, str):
            raise TypeError("Model client must return text")
        self.session_history.extend([
            {"role": "user", "content": user_prompt},
            {"role": "assistant", "content": response},
        ])
        return {
            "agent_role": role,
            "provider": self.provider,
            "response": response,
            "status": "UNVERIFIED_MODEL_OUTPUT",
        }
