"""docs/qa/m7-acceptance.md: ports must be plain digits."""
import unittest

from caimander import config


class QaM7Test(unittest.TestCase):
    def test_ports(self):
        for url in ("https://a.example", "https://a.example:8443/x", "https://[::1]:8443/", "https://xn--bcher-kva.example/"):
            config._domain(url, "t")
        for url in ("https://a.example:+80", "https://a.example:8_0", "https://a.example:８０"):
            with self.assertRaises(ValueError):
                config._domain(url, "t")


if __name__ == "__main__":
    unittest.main()
