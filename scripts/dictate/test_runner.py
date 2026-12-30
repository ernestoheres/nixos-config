import unittest
from unittest.mock import patch

from dictate import runner


class Runner(unittest.TestCase):
    def test_decisions(self):
        def scene(a, b):
            return (
                b"".join(
                    bytes((a if y % 4 < 2 else b) if 68 < x < 92 else (80, 80, 80))
                    for y in range(240)
                    for x in range(160)
                ),
                160,
                240,
            )

        self.assertIsNone(runner.decide(scene((90, 80, 70), (70, 60, 50)), 0))
        self.assertEqual(runner.decide(scene((220, 40, 40), (240, 240, 240)), 0), "Up")
        self.assertEqual(runner.decide(scene((30, 55, 92), (155, 155, 155)), 0), "Left")

    def test_focus_loss_before_input(self):
        game = {"address": "0x1", "class": "firefox", "title": "Subway Surfers | Poki"}
        with (
            patch.object(
                runner, "active", side_effect=[game, game, dict(game, title="Mail")]
            ),
            patch.object(runner, "observe", return_value=(bytes(100), 10, 10)),
            patch.object(runner, "decide", return_value="Up"),
            patch.object(runner, "run") as run,
            patch.object(runner, "check"),
            patch.object(runner, "log"),
        ):
            runner.play()
            run.assert_not_called()

    def test_trigger(self):
        self.assertTrue(runner.requested("Speel Subway Surfers."))
        self.assertFalse(runner.requested("Speel Subway Surfers niet."))
