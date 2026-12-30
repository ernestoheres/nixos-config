"""Offline regression tests. No real microphone, window operations or API calls."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from dictate import agent, context, desktop, input_batch, live, tools


def call(name, **args):
    return {"name": name, "arguments": json.dumps(args)}


class Workflow(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / "context.json"
        self.enterContext(patch.object(context, "CONTEXT", self.path))
        self.enterContext(patch.object(agent, "check"))
        self.enterContext(patch.object(agent, "log"))

    def test_batch_is_one_tool_call_and_one_observation(self):
        w = {"address": "0x1", "class": "gimp", "at": [5, 6], "size": [800, 600]}
        device = desktop.Desktop()
        device.frame = desktop.signature(w)
        seq = [
            {"op": "stroke", "points": [{"x": 100, "y": 100}, {"x": 200, "y": 200}]},
            {"op": "click", "x": 300, "y": 300},
            {"op": "type_text", "text": "label"},
            {"op": "press", "key": "Return"},
        ]
        with (
            patch.object(desktop, "active", return_value=w),
            patch.object(
                device, "capture", return_value={"image": "attached"}
            ) as capture,
            patch.object(
                input_batch, "monitor_bounds", return_value=(0, 0, 1920, 1080)
            ),
            patch.object(input_batch, "pointer") as pointer,
            patch.object(input_batch, "key_input") as keys,
        ):
            answer = tools.invoke(device, call("input_batch", actions=seq))
        self.assertEqual(answer["completed"], 4)
        self.assertEqual(pointer.call_count, 2)
        self.assertEqual(keys.call_count, 2)
        capture.assert_called_once_with(expected="0x1")

    def test_batch_aborts_on_focus_change(self):
        w = {"address": "0x1", "class": "gimp", "at": [5, 6], "size": [800, 600]}
        device = desktop.Desktop()
        device.frame = desktop.signature(w)
        seq = [{"op": "press", "key": "Ctrl+a"}, {"op": "type_text", "text": "label"}]
        with (
            patch.object(
                desktop, "active", side_effect=[w, w, {**w, "address": "0x2"}]
            ),
            patch.object(input_batch, "key_input") as keys,
        ):
            result = tools.invoke(device, call("input_batch", actions=seq))
        self.assertEqual(result["completed"], 1)
        keys.assert_called_once_with(seq[0])

    def test_invalid_last_input_prevents_entire_batch(self):
        device = Mock()
        for invalid in (
            {"op": "click", "x": True, "y": 100},
            {"op": "type_text", "text": "abc\nxyz"},
            {"op": "stroke", "points": []},
        ):
            with self.assertRaises(ValueError):
                tools.invoke(
                    device,
                    call(
                        "input_batch",
                        actions=[{"op": "click", "x": 50, "y": 50}, invalid],
                    ),
                )
        device.invoke.assert_not_called()

    def test_stroke_samples_stay_bounded_and_include_vertices(self):
        vertices = [(0, 0), (999, 300), (50, 900)] * 8
        points = input_batch.interpolate(vertices)
        self.assertLessEqual(len(points), input_batch.MAX_POINTER_SAMPLES)
        self.assertTrue(all(v in points for v in vertices))

    def test_fast_path_does_not_consume_a_compound_request(self):
        device = Mock(image=None, spec=["invoke", "image"])
        device.invoke.return_value = {"verified": True}
        model = Mock(return_value={"content": "ok"})
        task, text = context.start_task("Open een terminal")
        agent.agent(text, {}, device, task, model=model)
        device.invoke.assert_called_once_with("terminal", {"view": "shell"})
        model.assert_not_called()
        task, text = context.start_task(
            "Open een terminal en zet het volume op 30 procent"
        )
        agent.agent(text, {}, device, task, model=model)
        model.assert_called_once()

    def test_retry_and_checkpoint_do_not_repeat_input(self):
        device = Mock(image=None, spec=["invoke", "image"])
        device.invoke.return_value = {"app": "demo", "image": "attached"}
        task, text = context.start_task("Vul het veld in")
        fn = call("type_text", text="private draft")
        model = Mock(
            side_effect=[
                {"role": "assistant", "tool_calls": [{"id": "1", "function": fn}]},
                ConnectionResetError(),
                {"content": "klaar"},
            ]
        )
        self.assertEqual(agent.agent(text, {}, device, task, model=model), "klaar")
        device.invoke.assert_called_once()
        self.assertNotIn("private draft", self.path.read_text())
        self.assertIn("demo", context.start_task("Ga verder")[1])
        os.utime(self.path, (1, 1))
        self.assertIsNone(context.start_task("Ga verder")[0])

    def test_reject_invalid_tools_before_execution(self):
        device = Mock()
        for fn in (
            call("click", x=-1, y=12),
            call("press", key="Ctrl+Alt+Delete"),
            call("screenshot", extra=True),
        ):
            with self.assertRaises(ValueError):
                tools.invoke(device, fn)
        device.invoke.assert_not_called()

    def test_qute_click_uses_hints_and_invalidates_after_follow(self):
        w = {
            "address": "0x1",
            "class": "org.qutebrowser.qutebrowser",
            "at": [0, 0],
            "size": [900, 840],
        }
        device = desktop.Desktop()
        with (
            patch.object(desktop, "active", return_value=w),
            patch.object(desktop, "qute_command") as send,
            patch.object(desktop, "run", return_value=b"\xff\xd8mock") as run,
            patch.object(desktop.time, "sleep"),
        ):
            device.capture()
            device.invoke("click", {"x": 500, "y": 500})
            send.assert_called_once_with("hint --mode letter all")
            device.invoke("follow_hint", {"label": "AS"})
            send.assert_called_with("hint-follow as")
            self.assertIn("error", device.invoke("follow_hint", {"label": "AS"}))
            self.assertTrue(all(c.args[0] == "grim" for c in run.call_args_list))

    def test_live_only_returns_final_transcript(self):
        import wave

        folder = self.path.parent
        with wave.open(str(folder / "voice.wav"), "wb") as audio:
            audio.setparams((1, 2, 16000, 0, "NONE", ""))
            audio.writeframes(bytes(4800))
        (folder / "closed").touch()
        with patch.object(live, "connect") as connect:
            ws = connect.return_value.__enter__.return_value
            ws.recv.side_effect = [
                json.dumps({"message_type": kind, "text": msg})
                for kind, msg in [
                    ("session_started", ""),
                    ("partial_transcript", "open"),
                    ("committed_transcript", "open terminal"),
                ]
            ]
            self.assertEqual(live.stream(folder, "fake"), "open terminal")
            self.assertEqual(
                [json.loads(c.args[0])["commit"] for c in ws.send.call_args_list],
                [False, True],
            )
