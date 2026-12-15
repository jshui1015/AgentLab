"""Presentation state for a single live activity stream."""
from collections import deque
from html import escape


_STATES = {
    "running": "Running", "succeeded": "Completed", "failed": "Failed",
    "waiting": "Needs input", "cancelled": "Cancelled",
}


class LiveActivity:
    def __init__(self):
        self.active = {}
        self.history = deque(maxlen=50)

    def add(self, event):
        if event.category == "model":
            return False
        if event.state == "running":
            self.active[event.key] = event
            return True
        self.active.pop(event.key, None)
        self.history.append(event)
        return True

    def current(self):
        return sorted(reversed(self.active.values()), key=lambda event: event.priority, reverse=True)

    def chat_label(self, fallback):
        return next((event.label for event in self.current()), fallback)

    def chat_progress_markdown(self, header):
        """Render a clean, deduplicated live collaboration progress feed for the chat bubble."""
        icons = {"succeeded": "✅", "failed": "❌", "waiting": "⏸️", "cancelled": "⏹️"}
        clean_header = header.rstrip(".… ").strip()
        lines = [f"**{clean_header}**"]

        def _dedup(events):
            # Collapse nested "Running in Docker · <file>" when a richer "<agent> · Running Python · <file>" is present.
            specific_targets = set()
            for ev in events:
                if " · " in ev.label and not ev.label.startswith("Running in Docker"):
                    specific_targets.add(ev.label.rsplit(" · ", 1)[-1].strip())
            out = []
            seen = set()
            for ev in events:
                label = ev.label.strip()
                if label.startswith("Running in Docker · ") and label.split(" · ", 1)[1].strip() in specific_targets:
                    continue
                key = (ev.state, label)
                if key in seen:
                    continue
                seen.add(key)
                out.append(ev)
            return out

        recent_all = _dedup(list(self.history))
        older_count = max(0, len(recent_all) - 4)
        recent = recent_all[-4:]
        active = _dedup(self.current())[:3]
        if recent or active:
            lines.append("")
        if older_count:
            lines.append(f"*+{older_count} earlier step(s) completed*  ")
        for event in recent:
            icon = icons.get(event.state, "•")
            dur = f" *({event.elapsed:.1f}s)*" if event.elapsed is not None else ""
            lines.append(f"{icon} {event.label}{dur}  ")
        for event in active:
            lines.append(f"⏳ {event.label}  ")
        return "\n".join(lines)

    def render(self, *, running=False, fallback="Preparing the request"):
        current = self.current() if running else []
        history = list(reversed(self.history))
        title = "Live activity" if running else "Activity"
        if current:
            main = "".join(self._row(event) for event in current[:4])
            if len(current) > 4:
                main += f'<p class="activity-idle">+{len(current) - 4} active steps</p>'
        elif running:
            main = f'<p class="activity-idle" role="status">{escape(fallback)}</p>'
        elif history:
            main = self._row(history[0])
            history = history[1:]
        else:
            main = '<p class="activity-idle">No activity yet</p>'
        recent = ""
        if history:
            recent = ('<details class="activity-history"><summary>Recent activity</summary>'
                      '<div class="activity-history-list">' + "".join(self._row(event) for event in history)
                      + '</div></details>')
        state = " activity-running" if running else ""
        return (f'<div class="activity-panel{state}"><div class="activity-heading">{title}</div>'
                f'{main}{recent}</div>')

    @staticmethod
    def _row(event):
        status = _STATES.get(event.state, "")
        status_html = f'<span class="activity-state activity-state--{event.state}">{status}</span>' if status else ""
        duration = f'<span class="activity-duration">{event.elapsed:.2f} s</span>' if event.elapsed is not None else ""
        return f'<div class="activity-row">{status_html}<span>{escape(event.label)}</span>{duration}</div>'
