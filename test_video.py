"""Run with python3 -m unittest -v. Synthetic media only."""
import tempfile
import unittest
from pathlib import Path
import video as v


class Pipeline(unittest.TestCase):
    def test_bad_plan(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "new"
            v.init(root, False)
            p = v.read(root / "plan.json")
            self.assertEqual(len(v.prepare(root, p)[0]), 3)
            with self.assertRaises(ValueError):
                v.asset(root, "../outside")
            p["shots"][1]["id"] = "s1"
            with self.assertRaises(ValueError):
                v.validate(p)

    def test_delivery(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "campaign"
            v.init(root, True)
            p = v.read(root / "plan.json")
            with self.assertRaisesRegex(ValueError, "Demo"):
                v.package(root, p)
            p.update(demo=False, category="regulated", mix="mix.wav")
            v.ff("-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "6",
                 root / "assets/mix.wav")
            v.ff("-i", root / "assets/s1.mp4", "-frames:v", "1", root / "assets/test.png")
            p["shots"][0]["source"] = "test.png"
            v.write(root / "plan.json", p)
            _, frames = v.prepare(root, p)
            temp = root / "tmp"
            temp.mkdir()
            v.render(root, p, frames, temp)
            b = v.current(root, p)
            self.assertEqual(b["frames"], 180)
            self.assertTrue(b["audio"])
            with self.assertRaisesRegex(ValueError, "Unreviewed"):
                v.package(root, p)
            r = dict.fromkeys(v.read(root / "review.json"), "fixture")
            r.update(build=v.review_id(b), decision="approved", regulatory="")
            v.write(root / "review.json", r)
            with self.assertRaisesRegex(ValueError, "evidence"):
                v.package(root, p)
            r["regulatory"] = "fixture"
            v.write(root / "review.json", r)
            v.package(root, p)
            self.assertEqual(len(list(root.glob("release-*/master.mp4"))), 1)
            p["copy"] = "changed"
            v.write(root / "plan.json", p)
            with self.assertRaisesRegex(ValueError, "Stale"):
                v.package(root, p)
            p["shots"][1]["frames"] += 30
            with self.assertRaisesRegex(ValueError, "Short source"):
                v.render(root, p, frames + 30, temp)
