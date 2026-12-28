"""
Parsing of the frames, for CAN and for the older protocols. The car prints the
raw lines that a real adapter shows with the headers on.
"""

import unittest

import obd
from obd.OBDCommand import OBDCommand
from obd.protocols import ECU
from obd.protocols.protocol import Message, Protocol

from tests.base import ConnectedTestCase, quiet
from tests.car import lines

CAN_11 = "7E8 06 41 00 BE 3F A8 13"
CAN_29 = "18 DA F1 10 06 41 00 BE 3F A8 13"
LEGACY = "48 6B 10 41 00 BE 3F A8 13 AA"


class ProtocolTestCase(ConnectedTestCase):
    protocol = "6"
    pids = CAN_11

    def setUp(self):
        self.select(self.protocol, self.pids)

    def select(self, protocol, *pids):
        """ detect the ECUs again, with this answer to 0100 """
        self.car.answer({"0100": lines(*pids)})
        self.assertTrue(quiet(self.obd.interface.set_protocol, protocol))

    def messages(self, *raw, name="GET_DTC"):
        command = obd.commands[name]
        self.car.answer({command.command.decode(): lines(*raw)})
        return quiet(self.obd.interface.send_and_parse, command.command)

    def data(self, *raw, name="GET_DTC"):
        return [m.data.hex().upper() for m in self.messages(*raw, name=name)]


class AllProtocolTests(ProtocolTestCase):
    def test_names(self):
        for number, pids, name in (
                ("1", LEGACY, "SAE J1850 PWM"),
                ("2", LEGACY, "SAE J1850 VPW"),
                ("3", LEGACY, "ISO 9141-2"),
                ("4", LEGACY, "ISO 14230-4 (KWP 5BAUD)"),
                ("5", LEGACY, "ISO 14230-4 (KWP FAST)"),
                ("6", CAN_11, "ISO 15765-4 (CAN 11/500)"),
                ("7", CAN_29, "ISO 15765-4 (CAN 29/500)"),
                ("8", CAN_11, "ISO 15765-4 (CAN 11/250)"),
                ("9", CAN_29, "ISO 15765-4 (CAN 29/250)"),
                ("A", CAN_29, "SAE J1939 (CAN 29/250)")):
            self.select(number, pids)
            self.assertEqual(self.obd.protocol_name(), name)
            self.assertEqual(self.obd.protocol_id(), number)
            self.assertIn(ECU.ENGINE, self.obd.interface.ecus())

    def test_abstract_protocol(self):
        # the base class leaves the frames to the real protocols
        class Incomplete(Protocol):
            def parse_frame(self, frame):
                return True

        raw = [m.raw() for m in self.messages(CAN_11, name="PIDS_A")]
        with self.assertRaises(NotImplementedError):
            Protocol(raw)
        with self.assertRaises(NotImplementedError):
            Incomplete(raw)


class CanTests(ProtocolTestCase):
    def test_multi_frame_order(self):
        self.assertEqual(
            self.data("7E8 10 0A 43 04 01 43 01 96",
                      "7E8 21 02 34 03 00 00 00 00"), ["43040143019602340300"])

    def test_more_than_16_frames(self):
        payload = bytes(range(130)).hex()
        frames = ["7E8 10 82 " + payload[:12]] + [
            "7E8 2%X %s" % (n % 16, payload[i:i + 14])
            for n, i in enumerate(range(12, len(payload), 14), 1)]
        self.assertEqual(self.data(*frames), [payload.upper()])

    def test_incomplete_messages(self):
        first = "7E8 10 0A 43 04 01 43 01 96"
        second = "7E8 21 02 34 03 00 00 00 00"
        for raw in ((first,), (second,), (first, first, second),
                    (first, "7E8 22 02 34 03 00 00 00 00"),
                    ("7E8 10 00 43 04 01 43 01 96",),   # no length
                    ("7E8 00 43",),
                    ("7E8 42 43 00",),                  # unknown frame type
                    ("7E8 02",),                        # too short
                    ("7E8 1",),
                    ("7E8 02 43 0",),                   # half a byte
                    ("7E8 06 43 00 00 00 00 00 00 00 00",)):  # too long
            self.assertEqual(self.data(*raw), [], raw)

    def test_other_frames_are_ignored(self):
        self.assertEqual(
            self.data("7E8 30 00 00", "7E8 10 0A 43 04 01 43 01 96",
                      "7E8 21 02 34 03 00 00 00 00"), ["43040143019602340300"])

    def test_response_pending(self):
        self.assertEqual(self.data("7E8 03 7F 03 78"), [])
        self.assertEqual(self.data("7E8 03 7F 03 78", "7E8 04 43 01 01 43"),
                         ["43010143"])

    def test_dtc_padding(self):
        self.assertEqual(self.data("7E8 06 43 01 01 43 00 00"), ["43010143"])

    def test_requests_of_a_tester(self):
        for header, sender in (("7DF", 0xF1), ("7E0", 0xF1), ("7E9", 1)):
            message, = self.messages(header + " 02 01 00")
            self.assertEqual(message.tx_id, sender)

    def test_messages_of_the_adapter(self):
        message, = self.messages("CAN ERROR")
        self.assertEqual((message.raw(), message.parsed(), message.ecu),
                         ("CAN ERROR", False, ECU.UNKNOWN))

    def test_message_comparison(self):
        one, = self.messages("7E8 04 43 01 01 43")
        other, = self.messages("7E8 04 43 01 01 96")
        self.assertEqual(one.hex(), b"43010143")
        self.assertTrue(one == one)
        self.assertFalse(one == other)
        self.assertFalse(one == "43010143")
        self.assertIsNone(Message([]).tx_id)


class EcuTests(ProtocolTestCase):
    def ecus(self):
        return self.obd.interface._ELM327__protocol.ecu_map

    def test_known_ecus(self):
        self.select("6", CAN_11, "7E9 06 41 00 80 00 00 01",
                    "7EA 06 41 00 80 00 00 01")
        self.assertEqual(self.ecus(), {
            0: ECU.ENGINE, 1: ECU.TRANSMISSION, 2: ECU.UNKNOWN})

    def test_engine_with_another_address(self):
        self.select("6", "7EB 06 41 00 80 00 00 01",
                    "7EC 06 41 00 BE 3F A8 13")
        self.assertEqual(self.ecus()[4], ECU.ENGINE)  # it has more PIDs
        self.assertEqual(self.ecus()[3], ECU.UNKNOWN)

    def test_single_ecu(self):
        self.select("6", "7EB 06 41 00 80 00 00 01")
        self.assertEqual(self.ecus()[3], ECU.ENGINE)

    def test_no_ecu(self):
        self.select("6", "NO DATA")
        self.assertEqual(self.ecus(), {0: ECU.ENGINE, 1: ECU.TRANSMISSION})

    def test_filter(self):
        self.select("6", CAN_11, "7E9 06 41 00 80 00 00 01")
        self.car.answer({"010D": lines("7E8 03 41 0D 30", "7E9 03 41 0D 20")})
        speeds = []
        for ecu in (ECU.ENGINE, ECU.TRANSMISSION):
            command = OBDCommand("SPEED_2", "Speed", b"010D", 3,
                                 lambda messages: messages[0].data[2], ecu)
            speeds.append(self.obd.query(command, force=True).value)
        self.assertEqual(speeds, [0x30, 0x20])


class LegacyTests(ProtocolTestCase):
    protocol = "3"
    pids = LEGACY

    def test_single_frame(self):
        self.assertEqual(self.data("48 6B 10 41 0D 30 AA"), ["410D30"])

    def test_dtcs(self):
        for name, sid in (("GET_DTC", "43"), ("GET_CURRENT_DTC", "47"),
                          ("GET_PERMANENT_DTC", "4A")):
            self.car.answer({obd.commands[name].command.decode(): lines(
                "48 6B 10 %s 01 43 01 96 02 34 AA" % sid,
                "48 6B 10 %s 03 00 00 00 00 00 AA" % sid)})
            self.assertEqual(
                [code for code, _ in self.query(name)],
                ["P0143", "P0196", "P0234", "P0300"])

    def test_negative_response(self):
        self.assertEqual(self.data("83 F1 10 7F 03 11 AA"), [])

    def test_vin(self):
        self.car.answer({"0902": lines(
            "48 6B 10 49 02 02 57 5A 5A 5A AA",  # out of order
            "48 6B 10 49 02 01 00 00 00 57 AA",
            "48 6B 10 49 02 03 31 4B 5A 41 AA",
            "48 6B 10 49 02 04 57 30 30 30 AA",
            "48 6B 10 49 02 05 30 30 30 31 AA")})
        self.assertEqual(self.query("VIN"), b"WWZZZ1KZAW0000001")

    def test_calibration_ids_and_cvn(self):
        one, two = b"ABCDEFGH12345678", b"ZYXWVUTS87654321"
        frames = ["48 6B 10 49 04 %02X %s AA" % (n + 1, (one + two)[
            n * 4:n * 4 + 4].hex()) for n in range(8)]
        self.car.answer({
            "0904": lines(*frames),
            "0906": lines("48 6B 10 49 06 01 00 00 12 34 AA")})
        self.assertEqual(self.query("CALIBRATION_ID"), one)
        self.assertEqual(self.query("CVN"), "00001234")

    def test_wrong_frames(self):
        for raw in (("48 6B 10 4",),
                    ("48 6B 10 41 AA",),
                    ("48 6B 10 41 " + "00 " * 260,),
                    ("48 6B 10 41 0D 30 AA", "48 6B 10 43 01 43 AA"),
                    ("48 6B 10 49 02 01 00 00 00 57 AA",
                     "48 6B 10 49 02 03 31 4B 5A 41 AA")):
            self.assertEqual(self.data(*raw), [], raw[0][:20])

    def test_monitors_are_only_for_can(self):
        # the headers of this car are read again by query()
        command = obd.commands.MIDS_A
        self.assertFalse(self.obd.test_cmd(command))
        self.assertFalse(self.obd.test_cmd(command, warn=False))
        self.assertTrue(quiet(self.obd.query, command).is_null())


if __name__ == "__main__":
    unittest.main()
