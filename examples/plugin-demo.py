"""Executable example of the structured adapter and local policy contract."""


class DemoAdapter:
    def __init__(self):
        self.position = 0

    def observe(self):
        return {"position": self.position, "goal": 3}

    def trace(self, observation):
        # Optional compact facts that help compare policy decisions later.
        return {"position": observation["position"], "goal": observation["goal"]}

    def act(self, action):
        if action.get("type") != "step":
            raise ValueError(f"Unknown demo action: {action}")
        self.position += int(action.get("amount", 1))


def create_adapter():
    return DemoAdapter()


def decide(observation, memory):
    if observation["position"] >= observation["goal"]:
        return {"done": "success", "summary": "demo goal reached", "memory": memory}
    return {
        "action": {"type": "step", "amount": 1},
        "summary": f"position {observation['position']} / {observation['goal']}",
        "memory": memory,
    }

