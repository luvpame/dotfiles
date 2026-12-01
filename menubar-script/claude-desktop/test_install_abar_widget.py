import copy
import importlib.util
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).with_name("install-abar-widget.py")
spec = importlib.util.spec_from_file_location("install_abar_widget", MODULE_PATH)
install_abar_widget = importlib.util.module_from_spec(spec)
spec.loader.exec_module(install_abar_widget)


def config_fixture():
    return {
        "activeProfileId": "main",
        "userWidgets": [],
        "profiles": [
            {
                "id": "main",
                "isDefault": True,
                "multiDisplayLayout": {
                    "displays": [
                        {
                            "id": "display-1",
                            "bottomBar": {
                                "left": [
                                    {"identifier": "aerospace-spaces"},
                                    {"identifier": "aerospace-process"},
                                ],
                                "center": [],
                                "right": [],
                            },
                        }
                    ]
                },
            },
            {
                "id": "inactive",
                "isDefault": False,
                "multiDisplayLayout": {
                    "displays": [
                        {
                            "id": "display-2",
                            "topBar": {
                                "left": [
                                    {"identifier": "user-widget", "userWidgetIndex": 0},
                                    {"identifier": "user-widget", "userWidgetIndex": 2},
                                ],
                                "center": [],
                                "right": [],
                            },
                        }
                    ]
                },
            },
        ],
    }


class InstallAbarWidgetTest(unittest.TestCase):
    def test_install_adds_widget_after_aerospace_process(self):
        config = install_abar_widget.install_config(config_fixture(), "/tmp/status")

        self.assertEqual(1, len(config["userWidgets"]))
        widget = config["userWidgets"][0]
        self.assertEqual("Claude Desktop", widget["name"])
        self.assertEqual("/tmp/status", widget["command"])
        section = config["profiles"][0]["multiDisplayLayout"]["displays"][0]["bottomBar"]["left"]
        self.assertEqual("user-widget", section[2]["identifier"])
        self.assertEqual(0, section[2]["userWidgetIndex"])

    def test_install_replaces_stale_user_widget_references_in_every_profile(self):
        config = install_abar_widget.install_config(config_fixture(), "/tmp/status")
        inactive_section = config["profiles"][1]["multiDisplayLayout"]["displays"][0]["topBar"]["left"]

        self.assertEqual(1, len(inactive_section))
        self.assertEqual("user-widget", inactive_section[0]["identifier"])
        self.assertEqual(0, inactive_section[0]["userWidgetIndex"])

    def test_install_is_idempotent(self):
        once = install_abar_widget.install_config(config_fixture(), "/tmp/status")
        twice = install_abar_widget.install_config(copy.deepcopy(once), "/tmp/status")

        self.assertEqual(once, twice)


if __name__ == "__main__":
    unittest.main()
