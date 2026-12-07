"""RSI capability reporting without fabricated benchmark or patch results."""


class RavenRSIArbiter:
    def __init__(self, agent_name: str = "Raven-RSI-01"):
        self.agent_name = agent_name
        self.iteration = 0

    def trigger_bounded_cycle(self, subsystem: str) -> dict:
        return {
            "status": "BLOCKED_EXECUTOR_NOT_CONFIGURED",
            "iteration": self.iteration,
            "subsystem": subsystem,
            "regression_detected": None,
        }
