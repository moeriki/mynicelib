"""Message-building tests. The STATUS builder is anchored on the captured golden frame."""

import unittest

from mynicelib import crypto, messages
from mynicelib.messages import DoorStatus, T4Action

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


# Golden CHANGE vector — captured live from com.niceforyou.welcome 1.3.1,
# docs/capture-findings.md §7. Step-by-step (001 -> MDAx), <Sign> last.
CHANGE_SESSION_PW_HEX = "0f0e0d0c0b0a09080706050403020100f0e0d0c0b0a090807060504030201000"
CHANGE_GOLDEN_SIG = "MrlzL7g0fj58oO7K02y1Ddgh2P44v98TpTcgWUiatFQ="
CHANGE_GOLDEN_WIRE = (
    '<Request gw="" id="1537" protocolType="NHK" protocolVersion="1.0" '
    'source="ios_app_XXXXXXX" target="AA:BB:CC:DD:EE:FF" type="CHANGE">\r\n'
    "   <Devices>\r\n"
    '      <Device id="1">\r\n'
    "         <Services>\r\n"
    "            <T4Action>MDAx</T4Action>\r\n"
    "         </Services>\r\n"
    "      </Device>\r\n"
    "   </Devices>\r\n"
    f"   <Sign>{CHANGE_GOLDEN_SIG}</Sign>\r\n"
    "</Request>"
)


class TestChangeGolden(unittest.TestCase):
    def test_change_reproduces_captured_frame(self):
        xml = messages.build_change_request(
            msg_id=1537,
            source="ios_app_XXXXXXX",
            target="AA:BB:CC:DD:EE:FF",
            session_password=crypto.hex_to_bytes(CHANGE_SESSION_PW_HEX),
            action=T4Action.STEP_BY_STEP,
        )
        self.assertEqual(xml, CHANGE_GOLDEN_WIRE)

    def test_default_action_is_step_by_step(self):
        # The app tile sends step-by-step; that is our default and the byte-verified one.
        default = messages.build_change_request(
            msg_id=1537, source="ios_app_XXXXXXX", target="AA:BB:CC:DD:EE:FF",
            session_password=crypto.hex_to_bytes(CHANGE_SESSION_PW_HEX),
        )
        self.assertEqual(default, CHANGE_GOLDEN_WIRE)


class TestChangeMessage(unittest.TestCase):
    def test_change_uses_t4action_base64_not_dooraction(self):
        xml = messages.build_change_request(
            msg_id=258, source="s", target="AA:BB:CC:DD:EE:FF",
            session_password=b"\x00" * 32, action=T4Action.OPEN,
        )
        self.assertIn("<T4Action>MDAz</T4Action>", xml)  # base64("003")
        self.assertNotIn("<DoorAction>", xml)
        self.assertIn('<Device id="1">', xml)

    def test_sign_is_last_child_after_body(self):
        xml = messages.build_change_request(
            msg_id=258, source="s", target="AA:BB:CC:DD:EE:FF",
            session_password=b"\x00" * 32, action=T4Action.STEP_BY_STEP,
        )
        # <Sign> follows the whole <Devices> body, not preceding it.
        self.assertGreater(xml.index("<Sign>"), xml.index("</Devices>"))

    def test_signature_covers_the_body(self):
        # With <Sign> last, the signed prefix includes the <Devices> body, so a
        # different command must change the signature.
        session = b"\x11" * 32
        common = dict(msg_id=513, source="ios_app_XXXXXXX",
                      target="AA:BB:CC:DD:EE:FF", session_password=session)
        change = messages.build_change_request(action=T4Action.STEP_BY_STEP, **common)
        # Recompute expected sig over the prefix up to <Sign> — must match.
        prefix = change[: change.index("<Sign>")].encode("utf-8")
        expected = crypto.sign_prefix(prefix, session)
        self.assertIn(f"<Sign>{expected}</Sign>", change)
        # A different action yields a different body and therefore a different signature.
        other = messages.build_change_request(action=T4Action.CLOSE, **common)
        other_sig = other[other.index("<Sign>") + len("<Sign>") : other.index("</Sign>")]
        self.assertNotEqual(expected, other_sig)

    def test_t4action_wire_encoding(self):
        self.assertEqual(T4Action.STEP_BY_STEP.wire, "MDAx")
        self.assertEqual(T4Action.STOP.wire, "MDAy")
        self.assertEqual(T4Action.OPEN.wire, "MDAz")
        self.assertEqual(T4Action.CLOSE.wire, "MDA0")
        self.assertEqual(T4Action.RELEASE_AND_CLOSE.wire, "MDFh")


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
