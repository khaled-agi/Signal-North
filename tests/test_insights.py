import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_insights as B  # noqa: E402


class SignalLogic(unittest.TestCase):
    def test_rising_needs_majority_and_no_down_votes(self):
        self.assertEqual(B.signal(30, 20, 40, 0, 0, True)["status"], "Rising")
        self.assertEqual(B.signal(30, 0, 0, 0, 0, True)["status"], "Steady")
        self.assertEqual(B.signal(30, -20, 0, 0, 0, True)["status"], "Mixed")
        self.assertEqual(B.signal(-30, -20, -40, 0, 0, True)["status"], "Easing")
        self.assertEqual(B.signal(None, None, None, 0, 0, False)["status"], "Not enough data")

    def test_confidence(self):
        self.assertEqual(B.signal(30, 20, 40, 0, 0, True)["confidence"], "High")
        self.assertEqual(B.signal(30, None, None, 0, 0, True)["confidence"], "Low")

    def test_keyword_matching(self):
        self.assertIn("investment", B.match_text("Crypto trading platform scam costs Calgary man $200,000"))
        self.assertIn("impersonation", B.match_text("Scammers posing as bank employees target seniors"))
        self.assertNotIn("cyber", B.match_text("Students win hackathon"))


class Outputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, str(ROOT / "scripts/build_insights.py")], check=True)
        cls.ins = json.loads((ROOT / "data/insights.json").read_text(encoding="utf-8"))
        cls.enf = json.loads((ROOT / "data/enforcement_unified.json").read_text(encoding="utf-8"))

    def test_every_pattern_has_all_three_layers(self):
        for p in self.ins["patterns"]:
            self.assertTrue(p["analysis"]["happening"] and p["analysis"]["expect"], p["id"])
            for k in ("red_flags", "controls", "report"):
                self.assertTrue(p["actions"][k], (p["id"], k))

    def test_province_shares_are_rates_not_raw_counts(self):
        inv = next(p for p in self.ins["patterns"] if p["id"] == "investment")
        on = inv["provinces"]["ON"]
        self.assertAlmostEqual(on["per100k"], on["reports_pace"] / 16_200_000 * 1e5, delta=0.2)

    def test_enforcement_rows_are_sourced(self):
        acts = self.enf["actions"]
        self.assertGreater(len(acts), 50)
        self.assertTrue(all(a["url"] for a in acts))
        fin = [a for a in acts if a["agency"] == "FINTRAC"]
        self.assertTrue(all("laundering" in a["patterns"] for a in fin))
        self.assertGreater(sum(1 for a in fin if a["province"]), len(fin) * 0.7)


if __name__ == "__main__":
    unittest.main()
