"""Message-building tests. The STATUS builder is anchored on the captured golden frame."""

import unittest

from mynicelib import crypto, messages
from mynicelib.messages import DoorAction, DoorStatus

SESSION_PW_HEX = "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff"
GOLDEN_SIG = "4UjQJW0e0KinBZZ1I+t9tcY06717Uy9L1RBZuhorOmA="
GOLDEN_WIRE = (
    '<Request gw="" id="513" protocolType="NHK" protocolVersion="1.0" '
    'source="ios_app_XXXXXXX" target="AA:BB:CC:DD:EE:FF" type="STATUS">\r\n'
    "   <Sign>4UjQJW0e0KinBZZ1I+t9tcY06717Uy9L1RBZuhorOmA=</Sign>\r\n"
    "</Request>"
)


class TestStatusGolden(unittest.TestCase):
    def test_status_message_reproduces_captured_frame(self):
        xml = messages.build_status_request(
            msg_id=513,
            source="ios_app_XXXXXXX",
            target="AA:BB:CC:DD:EE:FF",
            session_password=crypto.hex_to_bytes(SESSION_PW_HEX),
        )
        self.assertEqual(xml, GOLDEN_WIRE)
        self.assertIn(f"<Sign>{GOLDEN_SIG}</Sign>", xml)


class TestSerializationRules(unittest.TestCase):
    def _status(self):
        return messages.build_status_request(
            msg_id=1, source="s", target="AA:BB:CC:DD:EE:FF",
            session_password=b"\x00" * 32,
        )

    def test_no_xml_prolog(self):
        self.assertTrue(self._status().startswith("<Request "))

    def test_gw_always_present_first(self):
        self.assertIn('<Request gw="" id=', self._status())

    def test_alphabetical_attribute_order(self):
        xml = self._status()
        order = ["gw=", "id=", "protocolType=", "protocolVersion=", "source=", "target=", "type="]
        positions = [xml.index(a) for a in order]
        self.assertEqual(positions, sorted(positions))

    def test_crlf_and_three_space_indent(self):
        xml = self._status()
        self.assertIn("\r\n   <Sign>", xml)
        self.assertNotIn("\n\n", xml)

    def test_target_keeps_colons(self):
        self.assertIn('target="AA:BB:CC:DD:EE:FF"', self._status())


class TestChangeMessage(unittest.TestCase):
    def test_change_open_has_sign_first_and_dooraction(self):
        xml = messages.build_change_request(
            msg_id=258, source="s", target="AA:BB:CC:DD:EE:FF",
            session_password=b"\x00" * 32, action=DoorAction.OPEN,
        )
        self.assertLess(xml.index("<Sign>"), xml.index("<Devices>"))
        self.assertIn("<DoorAction>open</DoorAction>", xml)
        self.assertIn('<Device id="1">', xml)

    def test_change_signature_covers_only_envelope_prefix(self):
        # Because <Sign> is first, the signed prefix equals the STATUS-style prefix:
        # the body must not change the signature.
        session = b"\x11" * 32
        change = messages.build_change_request(
            msg_id=513, source="ios_app_XXXXXXX", target="AA:BB:CC:DD:EE:FF",
            session_password=session, action=DoorAction.CLOSE,
        )
        # Recompute expected sig over the prefix up to <Sign>.
        prefix = change[: change.index("<Sign>")].encode("utf-8")
        expected = crypto.sign_prefix(prefix, session)
        self.assertIn(f"<Sign>{expected}</Sign>", change)


class TestConnectAndParsing(unittest.TestCase):
    def test_connect_is_unsigned(self):
        xml = messages.build_connect_request(
            msg_id=1, source="s", target="t", username="user_00000", cc="DEADBEEF",
        )
        self.assertNotIn("<Sign>", xml)
        self.assertIn('type="CONNECT"', xml)
        self.assertIn('cc="DEADBEEF"', xml)
        self.assertIn('username="user_00000"', xml)

    def test_parse_connect_response(self):
        raw = (
            '<Response gw="" id="1" protocolType="NHK" protocolVersion="1.0" '
            'source="AA:BB:CC:DD:EE:FF" target="s" type="CONNECT">'
            '<Authentication id="513" sc="0011AABB"/></Response>'
        )
        env = messages.parse_envelope(raw)
        self.assertEqual(env.tag, "Response")
        self.assertEqual(env.msg_id, 1)
        auth = messages.parse_authentication(env)
        self.assertEqual(auth["id"], "513")
        self.assertEqual(auth["sc"], "0011AABB")

    def test_parse_status_response_door_state(self):
        raw = (
            '<Response id="2" type="STATUS"><Devices><Device id="1"><Properties>'
            "<DoorStatus>opening</DoorStatus><Obstruct>0</Obstruct>"
            "</Properties></Device></Devices></Response>"
        )
        env = messages.parse_envelope(raw)
        self.assertEqual(messages.parse_door_status(env, "1"), DoorStatus.OPENING)

    def test_parse_event_and_error_detection(self):
        raw = (
            '<Event id="9" type="CHANGE"><Devices><Device id="1"><Properties>'
            "<DoorStatus>closed</DoorStatus></Properties></Device></Devices></Event>"
        )
        env = messages.parse_envelope(raw)
        self.assertEqual(env.tag, "Event")
        self.assertFalse(env.has_error)
        self.assertEqual(messages.parse_door_status(env), DoorStatus.CLOSED)

    def test_error_child_detected(self):
        env = messages.parse_envelope('<Response id="3" type="CHANGE"><Error>nope</Error></Response>')
        self.assertTrue(env.has_error)

    def test_clean_strips_prolog(self):
        env = messages.parse_envelope('<?xml version="1.0"?>\n<Response id="4" type="STATUS"/>')
        self.assertEqual(env.msg_id, 4)

    def test_unknown_door_status(self):
        self.assertEqual(DoorStatus.parse("weird"), DoorStatus.UNKNOWN)
        self.assertEqual(DoorStatus.parse(None), DoorStatus.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
