import importlib.util
import os
import pathlib
import unittest


ROOT = pathlib.Path(__file__).parents[1]
os.environ.setdefault("ADAM_UI_KEY", "test-only-key")
SPEC = importlib.util.spec_from_file_location("ui_server", ROOT / "src" / "ui" / "ui_server.py")
UI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(UI)


class UICommandTest(unittest.TestCase):
    def test_mission_step_is_bounded_and_selects_hand(self):
        command = UI.mission_step("8:right")
        self.assertIn("MISSION_HAND=right", command)
        self.assertEqual(command[-2:], ["--only", "8"])
        with self.assertRaises(ValueError):
            UI.mission_step("0:right")
        with self.assertRaises(ValueError):
            UI.mission_step("19:right")
        with self.assertRaises(ValueError):
            UI.mission_step("8:v1")

    def test_direct_controls_build_existing_adam_commands(self):
        self.assertEqual(UI.CMDS["odomstart"][0](None), [UI.ADAM, "nav", "odom"])
        self.assertEqual(UI.CMDS["release"][0]("right"), [UI.ADAM, "release", "right"])
        self.assertEqual(UI.CMDS["holding"][0]("left"), [UI.ADAM, "holding", "left"])

    def test_motion_commands_stay_guarded(self):
        for name in ("release", "missionstep", "navgo", "pose", "run", "fullrun"):
            self.assertTrue(UI.CMDS[name][1], name)


if __name__ == "__main__":
    unittest.main()
