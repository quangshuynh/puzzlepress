"""The shared limit on generation work."""


class BudgetSpent(Exception):
    """The attempt limit was reached; `generate_word_search` turns it into an error."""


class Budget:
    """Counts attempts across every restart of one puzzle."""

    def __init__(self, most: int) -> None:
        self.most = most
        self.spent = 0

    def spend(self) -> None:
        if self.spent >= self.most:
            raise BudgetSpent
        self.spent += 1
