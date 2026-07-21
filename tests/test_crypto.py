"""Crypto tests, anchored on the captured golden vector (docs/capture-findings.md §5)."""

import unittest

from mynicelib import crypto


# The verified STATUS signature capture.
SESSION_PW_HEX = "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff"
GOLDEN_PREFIX = (
    '<Request gw="" id="513" protocolType="NHK" protocolVersion="1.0" '
    'source="ios_app_XXXXXXX" target="AA:BB:CC:DD:EE:FF" type="STATUS">\r\n   '
)
GOLDEN_SIG = "4UjQJW0e0KinBZZ1I+t9tcY06717Uy9L1RBZuhorOmA="


class TestSignGoldenVector(unittest.TestCase):
    def test_status_signature_matches_capture(self):
        session_password = crypto.hex_to_bytes(SESSION_PW_HEX)
        sig = crypto.sign_prefix(GOLDEN_PREFIX.encode("utf-8"), session_password)
        self.assertEqual(sig, GOLDEN_SIG)


class TestPrimitives(unittest.TestCase):
    def test_invert_reverses(self):
        self.assertEqual(crypto.invert(b"\x01\x02\x03"), b"\x03\x02\x01")

    def test_hex_roundtrip_upper(self):
        self.assertEqual(crypto.bytes_to_hex_upper(b"\xab\xcd"), "ABCD")
        self.assertEqual(crypto.hex_to_bytes("abcd"), b"\xab\xcd")

    def test_sha256_concatenates_parts_in_order(self):
        import hashlib

        expected = hashlib.sha256(b"abc" + b"def").digest()
        self.assertEqual(crypto.sha256(b"abc", b"def"), expected)

    def test_next_hex_int_is_8_upper_hex(self):
        val = crypto.next_hex_int()
        self.assertEqual(len(val), 8)
        self.assertEqual(val, val.upper())
        int(val, 16)  # parses as hex

    def test_msg_id_no_session_is_counter(self):
        self.assertEqual(crypto.next_msg_id(7), 7)

    def test_msg_id_with_session_packs_low_byte(self):
        # session id 513 -> low byte 0x01; counter 2 -> high bytes.
        self.assertEqual(crypto.next_msg_id(2, session_id=513), (513 & 0xFF) | (2 << 8))

    def test_session_password_derivation_shape(self):
        pw = crypto.derive_session_password("AB" * 32, "0011", "2233")
        self.assertEqual(len(pw), 32)

    def test_pairing_password_is_64_hex_upper(self):
        pw = crypto.derive_pairing_password("753-1234", "00AA", "11BB")
        self.assertEqual(len(pw), 64)
        self.assertEqual(pw, pw.upper())
        int(pw, 16)


if __name__ == "__main__":
    unittest.main()
