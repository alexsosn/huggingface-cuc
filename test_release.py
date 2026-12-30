import unittest
from types import SimpleNamespace
from build_parquet import FORMATS, render
from publish import candidates


class Releases(unittest.TestCase):
    def test_notation_columns_identify_the_cuc_reading(self):
        actual = {name: fmt for name, fmt in FORMATS.items() if fmt.startswith("text-trans-")}
        self.assertEqual(
            actual,
            {
                f"cuc_in_{style}_notation": f"text-trans-{style}"
                for style in ("ktu", "udb", "eupt", "dulat", "pardee")
            },
        )

    def test_only_new_stable_versions_in_numeric_order(self):
        releases = [
            dict(tag_name=t, draft=False, prerelease=False)
            for t in ("v0.10.0", "v0.4.0", "v0.5.0", "v0.6.0", "test", "v0.6.0-rc1")
        ]
        releases.extend(
            [
                dict(tag_name="v0.7.0", draft=True, prerelease=False),
                dict(tag_name="v0.8.0", draft=False, prerelease=True),
            ]
        )
        self.assertEqual(candidates(releases, "0.5.0"), ["0.6.0", "0.10.0"])
        self.assertEqual(candidates(releases, "0.10.0"), [])

    def test_preserve_slot_text_and_escape_markup(self):
        def feature(values):
            return SimpleNamespace(v=values.get)

        F = SimpleNamespace(
            sign=feature({1: "<", 2: " ", 3: "x", 4: "b"}),
            emen=feature({1: "restored", 2: "restored"}),
            cert=feature({1: "False"}),
            after=feature({1: "&", 3: "."}),
            trailer=feature({9: "."}),
            synthetic=feature({3: "True"}),
        )
        api = SimpleNamespace(F=F, L=SimpleNamespace(u=lambda *args: (9,)))
        plain, html = render(api, [1, 2, 3, 4])
        self.assertEqual(plain, "[<]&[ ]b")
        self.assertIn('<span class="uncertain">&lt;</span>', html)
        self.assertIn("&amp;", html)
        self.assertNotIn("x", html)


if __name__ == "__main__":
    unittest.main()
