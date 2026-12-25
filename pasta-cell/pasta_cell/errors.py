"""The kinds of trouble the program distinguishes.

The class says how far the trouble reaches, the code says what it is. Codes are keys of
config/messages.yaml, where the text for the person at the machine lives.
"""


class Fault(Exception):
    """Base class. `info` fills the blanks in the message text."""

    def __init__(self, code: str, **info):
        self.code = code
        self.info = info
        super().__init__(code if not info else code + " " + ", ".join(f"{k}={v}" for k, v in info.items()))


class StopFault(Fault):
    """The machine must stop now and a person has to come. After Start everything goes through recovery."""


class SafetyTrip(StopFault):
    """The hard-wired safety chain opened (emergency stop or door)."""


class DishFault(Fault):
    """This dish is lost, but the machine can get rid of it and clean up by itself."""


class CupFault(Fault):
    """This cup cannot be used. Another one may do."""


class Refused(Exception):
    """An interlock said no. In automatic mode this means a mistake in the sequence, never normal."""

    def __init__(self, why: str):
        self.why = why
        super().__init__(why)


class CommandError(Exception):
    """A command from the screen or the till cannot be carried out. The text is shown as it is."""
