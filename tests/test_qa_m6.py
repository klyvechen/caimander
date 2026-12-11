"""docs/qa/m6-acceptance.md: data inside IEND, JPEG 0xF0-0xFD segments, iCCP names."""
import struct
import unittest
import zlib

from caimander import images


def chunk(kind, data=b""):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


PNG_HEAD = images.PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
IDAT = chunk(b"IDAT", zlib.compress(b"\x00\x00"))


class QaM6Test(unittest.TestCase):
    def test_iend_is_written_empty(self):
        _, out = images.clean(PNG_HEAD + IDAT + chunk(b"IEND", b"SECRET-IN-IEND"))
        self.assertNotIn(b"SECRET", out)
        self.assertTrue(out.endswith(chunk(b"IEND")))

    def test_iccp_name_is_dropped(self):
        _, out = images.clean(PNG_HEAD + chunk(b"iCCP", b"SECRET-NAME\x00\x00" + zlib.compress(b"x")) + IDAT + chunk(b"IEND"))
        self.assertNotIn(b"SECRET", out)

    def test_jpeg_jpgn_segments_are_dropped(self):
        seg = lambda marker, body: bytes([0xFF, marker]) + struct.pack(">H", len(body) + 2) + body
        data = b"\xff\xd8" + seg(0xF3, b"SECRET-JPG3") + seg(0xDA, b"\x01\x01\x00") + b"\x12\x34" + b"\xff\xd9"
        _, out = images.clean(data)
        self.assertNotIn(b"SECRET", out)


if __name__ == "__main__":
    unittest.main()
