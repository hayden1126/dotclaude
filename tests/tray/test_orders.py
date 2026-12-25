"""The Tray's store under random orders of events, on fixed seeds (orders.py has the rules)."""
import unittest

import orders

SEEDS = 300  # about 10 s


class Orders(unittest.TestCase):
    def test_every_rule_holds(self):
        for seed in range(SEEDS):
            with self.subTest(seed=seed):
                orders.run(seed)


if __name__ == "__main__":
    unittest.main()
