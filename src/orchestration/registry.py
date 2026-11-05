"""Runtime-owned directory of registered agents and human participants."""
from dataclasses import replace

from src.orchestration.models import AgentProfile


class AgentRegistry:
    def __init__(self):
        self._agents = {}
        self._humans = set()

    def register(self, profile: AgentProfile) -> None:
        if not isinstance(profile, AgentProfile):
            raise ValueError("需要 AgentProfile")
        self._check_new_id(profile.id)
        if profile.id.startswith("human:") or not profile.role.strip():
            raise ValueError("Agent 身份或角色无效")
        self._agents[profile.id] = replace(profile, capabilities=tuple(profile.capabilities),
                                          allowed_tools=tuple(profile.allowed_tools))

    def register_human(self, participant_id: str = "human:user") -> None:
        self._check_new_id(participant_id)
        if not participant_id.startswith("human:"):
            raise ValueError("人类身份必须以 human: 开头")
        self._humans.add(participant_id)

    def _check_new_id(self, participant_id):
        if not isinstance(participant_id, str) or not participant_id.strip():
            raise ValueError("身份不能为空")
        if self.contains(participant_id):
            raise ValueError("身份已经注册")

    def contains(self, participant_id: str) -> bool:
        return participant_id in self._agents or participant_id in self._humans

    def get(self, agent_id: str) -> AgentProfile:
        if agent_id not in self._agents:
            raise ValueError("Agent 未注册")
        return self._agents[agent_id]

    def find(self, capability: str | None = None) -> tuple[AgentProfile, ...]:
        return tuple(profile for profile in self._agents.values()
                     if capability is None or capability in profile.capabilities)

    def allows_tool(self, agent_id: str, tool_name: str) -> bool:
        return tool_name in self.get(agent_id).allowed_tools
