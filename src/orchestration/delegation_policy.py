"""Explicit runtime grants. Model text never grants delegation authority."""


class DelegationPolicy:
    def __init__(self, rules=None):
        # Each triple is (sender role, requested capability, receiver role).
        defaults = {
            ("coder", "researcher", "researcher"),
            ("verifier", "researcher", "researcher"),
            ("supervisor", "researcher", "researcher"),
            ("supervisor", "coder", "coder"),
            ("supervisor", "verifier", "verifier"),
        }
        source = defaults if rules is None else rules
        for rule in source:
            if (not isinstance(rule, tuple) or len(rule) != 3
                    or not all(isinstance(x, str) and x.strip() for x in rule)):
                raise ValueError("委派规则必须为发送角色、能力、接收角色三元组")
        self.rules = frozenset(source)

    def allows(self, sender, receiver, capability):
        role_capability = receiver.role if capability == receiver.id else capability
        return (sender.id != receiver.id
                and "delegate_task" in sender.allowed_tools
                and capability in receiver.capabilities
                and (sender.role, role_capability, receiver.role) in self.rules)
