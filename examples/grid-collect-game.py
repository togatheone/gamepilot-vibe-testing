"""Small self-contained game for learning and exercising GamePilot adapters.

The player must collect a key and reach the exit through a walled grid.
No model calls or third-party packages are used during play.
"""

from collections import deque


class GridCollectGame:
    width = 8
    height = 6
    walls = {
        (2, 0), (2, 1), (2, 2), (4, 1), (4, 2), (4, 3),
        (1, 4), (2, 4), (5, 1), (6, 1),
    }

    def __init__(self):
        self.player = (0, 0)
        self.key = (6, 4)
        self.exit = (7, 5)
        self.has_key = False
        self.moves = 0
        self.failed = False

    def observe(self):
        return {
            "player": list(self.player),
            "key": list(self.key),
            "exit": list(self.exit),
            "has_key": self.has_key,
            "walls": [list(point) for point in sorted(self.walls)],
            "grid_size": [self.width, self.height],
            "failed": self.failed,
        }

    def trace(self, observation):
        return {
            "position": observation["player"],
            "phase": "exit" if observation["has_key"] else "key",
            "has_key": observation["has_key"],
        }

    def act(self, action):
        if action.get("type") != "move":
            raise ValueError(f"Unknown grid action: {action}")
        dx, dy = int(action["dx"]), int(action["dy"])
        if abs(dx) + abs(dy) != 1:
            raise ValueError("A move must change exactly one grid cell")
        destination = (self.player[0] + dx, self.player[1] + dy)
        if (not 0 <= destination[0] < self.width or
                not 0 <= destination[1] < self.height or
                destination in self.walls):
            self.failed = True
            return
        self.player = destination
        self.moves += 1
        if self.player == self.key:
            self.has_key = True


def create_adapter():
    return GridCollectGame()


def shortest_path(start, goal, walls, width, height):
    start, goal = tuple(start), tuple(goal)
    blocked = {tuple(point) for point in walls}
    queue = deque([start])
    previous = {start: None}
    while queue:
        current = queue.popleft()
        if current == goal:
            break
        for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
            nxt = (current[0] + dx, current[1] + dy)
            if (0 <= nxt[0] < width and 0 <= nxt[1] < height and
                    nxt not in blocked and nxt not in previous):
                previous[nxt] = current
                queue.append(nxt)
    if goal not in previous:
        return []
    path = []
    cursor = goal
    while cursor != start:
        path.append(cursor)
        cursor = previous[cursor]
    path.reverse()
    return path


def decide(observation, memory):
    if observation["failed"]:
        return {"done": "failure", "summary": "grid move hit a wall",
                "memory": memory}
    target = observation["exit"] if observation["has_key"] else observation["key"]
    if observation["has_key"] and observation["player"] == observation["exit"]:
        return {"done": "success", "summary": "key collected; exit reached",
                "memory": memory}
    path = shortest_path(observation["player"], target, observation["walls"],
                         *observation["grid_size"])
    if not path:
        return {"done": "failure", "summary": "no route to current objective",
                "memory": memory}
    dx = path[0][0] - observation["player"][0]
    dy = path[0][1] - observation["player"][1]
    label = "moving to exit" if observation["has_key"] else "moving to key"
    return {"action": {"type": "move", "dx": dx, "dy": dy},
            "summary": label, "memory": memory}

