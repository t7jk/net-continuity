"""Testy logiki bez sieci: python3 -m unittest discover -s tests (z katalogu projektu)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from net_continuity import decide  # noqa: E402
from net_continuity.config import Config  # noqa: E402
from net_continuity.inventory import Inventory  # noqa: E402

A = {"aa": "192.168.0.1", "bb": "192.168.0.20", "cc": "192.168.0.21"}


class Decide(unittest.TestCase):
    cfg = Config()

    def test_home_ok_majority(self):
        self.assertTrue(decide.home_ok(A, {"aa": ("192.168.0.1", ""), "bb": ("192.168.0.20", "")}, 0.5))

    def test_router_off_but_devices_answer(self):
        self.assertTrue(decide.home_ok(A, {"bb": ("192.168.0.20", ""), "cc": ("192.168.0.21", "")}, 0.5))

    def test_same_ip_other_mac_does_not_count(self):
        self.assertFalse(decide.home_ok(A, {"xx": ("192.168.0.1", ""), "bb": ("192.168.0.99", "")}, 0.5))

    def test_switch_on_mac_evidence(self):
        self.assertEqual(decide.decide_switch(60, True, 0.67, self.cfg), decide.SWITCH)

    def test_wait_without_evidence(self):
        self.assertEqual(decide.decide_switch(120, True, 0.0, self.cfg), decide.WAIT)

    def test_switch_after_timeout(self):
        self.assertEqual(decide.decide_switch(300, True, 0.0, self.cfg), decide.SWITCH)

    def test_no_foreign_offer_stays(self):
        self.assertEqual(decide.decide_switch(900, False, None, self.cfg), decide.STAY)

    def test_too_early(self):
        self.assertEqual(decide.decide_switch(30, True, 1.0, self.cfg), decide.WAIT)

    def test_moved_ratio(self):
        self.assertAlmostEqual(decide.moved_ratio(A, {"aa": 1, "bb": 1, "zz": 1}), 2 / 3)


class Inv(unittest.TestCase):
    def test_anchor_needs_presence(self):
        inv = Inventory(os.path.join(tempfile.mkdtemp(), "i.json"))
        for i in range(10):
            found = {"cam": ("192.168.0.20", "AltoBeam")}
            if i < 3:
                found["phone"] = ("192.168.0.50", "")
            inv.update(found)
        anchors = inv.anchors(0.7, 3)
        self.assertIn("cam", anchors)
        self.assertNotIn("phone", anchors)
        inv.save()
        self.assertEqual(Inventory(inv.path).scans, 10)


if __name__ == "__main__":
    unittest.main()
