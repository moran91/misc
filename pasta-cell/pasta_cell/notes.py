"""Messages for the person at the machine. The texts live in config/messages.yaml, in plain language."""


class _Blank(dict):
    def __missing__(self, key):
        return "?"


class Notes:
    """Things a person should know or do while the machine goes on working or waits.

    A fault that stops the machine is not kept here but in Machine.alarm; both use the same texts.
    """

    def __init__(self, messages: dict, clock):
        self.messages, self.clock = messages, clock
        self.items: dict[str, dict] = {}
        self.on_new = None

    def text(self, code: str, info: dict | None = None) -> dict:
        m = self.messages.get(code)
        if m is None:
            m = {"title": f"Unknown message {code}", "text": "Call the technician.", "do": []}
        blank = _Blank(info or {})
        return {"code": code, "title": m["title"].format_map(blank), "text": (m.get("text") or "").format_map(blank),
                "do": [d.format_map(blank) for d in m.get("do") or []], "level": m.get("level", "stop"),
                "buttons": m.get("buttons") or []}

    def show(self, code: str, key: str | None = None, **info) -> None:
        k = f"{code}:{key}" if key is not None else code
        old = self.items.get(k)
        if old and old["info"] == info:
            return
        self.items[k] = {"code": code, "key": key, "info": info, "since": old["since"] if old else self.clock.wall()}
        if self.on_new and not old:
            self.on_new(code, info)

    def clear(self, code: str, key: str | None = None) -> None:
        self.items.pop(f"{code}:{key}" if key is not None else code, None)

    def clear_all(self, code: str) -> None:
        for k in [k for k, v in self.items.items() if v["code"] == code]:
            del self.items[k]

    def shown(self, code: str) -> bool:
        return any(v["code"] == code for v in self.items.values())

    def as_list(self) -> list[dict]:
        return [{**self.text(v["code"], v["info"]), "key": v["key"], "info": v["info"], "since": v["since"]}
                for v in self.items.values()]
