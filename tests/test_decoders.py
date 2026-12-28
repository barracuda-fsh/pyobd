"""
Values of the sensors. The expected results come from the formulas of
SAE J1979, not from the emulator.
"""

import unittest

import obd
from obd import decoders
from obd.UnitsAndScaling import Unit, UAS_IDS, to_imperial
from obd.codes import AIR_STATUS, FUEL_STATUS, FUEL_TYPES, OBD_COMPLIANCE

from tests.base import ConnectedTestCase, known_problem, quiet
from tests.car import lines


class SensorTests(ConnectedTestCase):
    def check(self, name, data, magnitude, unit):
        request = obd.commands[name].command.decode()
        value = self.query(name, "4" + request[1:] + data)
        self.assertAlmostEqual(value.magnitude, magnitude, 3, name)
        self.assertEqual(value.units, unit, name)

    def test_formulas(self):
        for case in (
                ("ENGINE_LOAD", "80", 50.196, Unit.percent),
                ("COOLANT_TEMP", "7B", 83, Unit.celsius),
                ("COOLANT_TEMP", "00", -40, Unit.celsius),
                ("SHORT_FUEL_TRIM_1", "00", -100, Unit.percent),
                ("SHORT_FUEL_TRIM_1", "80", 0, Unit.percent),
                ("FUEL_PRESSURE", "20", 96, Unit.kilopascal),
                ("INTAKE_PRESSURE", "64", 100, Unit.kilopascal),
                ("RPM", "1AF8", 1726, Unit.rpm),
                ("SPEED", "30", 48, Unit.kph),
                ("TIMING_ADVANCE", "90", 8, Unit.degree),
                ("MAF", "0100", 2.56, Unit.gps),
                ("O2_B1S1", "5AFF", 0.45, Unit.volt),
                ("O2_S1_WR_VOLTAGE", "80004000", 2, Unit.volt),
                ("O2_S1_WR_CURRENT", "80008100", 1, Unit.milliampere),
                ("EVAP_VAPOR_PRESSURE", "FFFC", -1, Unit.pascal),
                ("EVAP_VAPOR_PRESSURE", "0004", 1, Unit.pascal),
                ("EVAP_VAPOR_PRESSURE_ABS", "00C8", 1, Unit.kilopascal),
                ("ABSOLUTE_LOAD", "00FF", 100, Unit.percent),
                ("MAX_MAF", "0A000000", 100, Unit.gps),
                ("FUEL_INJECT_TIMING", "6980", 1, Unit.degree),
                ("FUEL_RATE", "0064", 5, Unit.liters_per_hour),
                ("WARMUPS_SINCE_DTC_CLEAR", "05", 5, Unit.count),
                ("ODOMETER", "0000EA5C", 5999.6, Unit.kilometer)):
            with self.subTest(case[0], data=case[1]):
                self.check(*case)

    @known_problem(105)
    def test_evap_pressure_alt(self):
        # signed 16-bit value, 1 Pa per bit
        self.check("EVAP_VAPOR_PRESSURE_ALT", "0001", 1, Unit.pascal)

    def test_o2_sensors(self):
        t, f = True, False
        self.assertEqual(self.query("O2_SENSORS", "41 13 C1"),
                         ((), (t, f, f, f), (f, f, t, t)))
        self.assertEqual(self.query("O2_SENSORS_ALT", "41 1D C1"),
                         ((), (t, f), (f, f), (f, f), (t, t)))

    def test_aux_input(self):
        self.assertIs(self.query("AUX_INPUT_STATUS", "41 1E 80"), True)
        self.assertIs(self.query("AUX_INPUT_STATUS", "41 1E 00"), False)

    def test_supported_pids(self):
        value = self.query("PIDS_B", "41 20 80 00 00 01")
        self.assertEqual(str(value), "1" + "0" * 30 + "1")
        self.assertEqual((len(value), value.num_set(), value.num_cleared()),
                         (32, 2, 30))
        self.assertEqual((value[0], value[1], value[99]), (True, False, False))
        self.assertEqual((value[0:2], value[90:]), ([True, False], []))
        self.assertEqual((value.value(0, 4), value.value(90, 95)), (8, 0))

    def test_fuel_status(self):
        for data, expected in (
                ("02 00", (FUEL_STATUS[1], "")),
                ("02 04", (FUEL_STATUS[1], FUEL_STATUS[2])),
                ("80 02", ("", FUEL_STATUS[1])),   # unknown value
                ("02 80", (FUEL_STATUS[1], "")),
                ("00 00", None)):
            self.assertEqual(self.query("FUEL_STATUS", "41 03 " + data),
                             expected, data)

    def test_air_status(self):
        for data, expected in (("04", AIR_STATUS[2]), ("10", None),
                               ("00", None), ("03", None)):
            self.assertEqual(
                self.query("AIR_STATUS", "41 12 " + data), expected, data)

    def test_tables(self):
        self.assertEqual(
            self.query("OBD_COMPLIANCE", "41 1C 06"), OBD_COMPLIANCE[6])
        self.assertIsNone(self.query("OBD_COMPLIANCE", "41 1C FE"))
        self.assertEqual(self.query("FUEL_TYPE", "41 51 01"), FUEL_TYPES[1])
        self.assertIsNone(self.query("FUEL_TYPE", "41 51 FE"))

    def test_status(self):
        spark = self.query("STATUS", "41 01 83 07 65 04")
        self.assertEqual((spark.MIL, spark.DTC_count, spark.ignition_type),
                         (True, 3, "spark"))
        self.assertTrue(spark.MISFIRE_MONITORING.available)
        self.assertTrue(spark.CATALYST_MONITORING.available)
        self.assertTrue(spark.CATALYST_MONITORING.complete)
        self.assertFalse(spark.EVAPORATIVE_SYSTEM_MONITORING.complete)
        self.assertEqual(
            str(spark.EVAPORATIVE_SYSTEM_MONITORING),
            "Test EVAPORATIVE_SYSTEM_MONITORING: Available, Incomplete")
        self.assertEqual(
            str(spark.PM_FILTER_MONITORING), "Test : Unavailable, Incomplete")

        diesel = self.query("STATUS", "41 01 00 0F 03 02")
        self.assertEqual(diesel.ignition_type, "compression")
        self.assertTrue(diesel.NMHC_CATALYST_MONITORING.complete)
        self.assertFalse(diesel.NOX_SCR_AFTERTREATMENT_MONITORING.complete)

    def test_voltage_and_version(self):
        value = self.query("ELM_VOLTAGE", lines("12.6V"))
        self.assertEqual((value.magnitude, value.units), (12.6, Unit.volt))
        self.assertIsNone(self.query("ELM_VOLTAGE", lines("?")))
        self.assertEqual(self.query("ELM_VERSION"), "ELM327 v1.5")

    def test_freeze_frame(self):
        value = self.query("DTC_COOLANT_TEMP", "42 05 00 82")
        self.assertEqual(value, Unit.Quantity(90, Unit.celsius))
        self.assertIsNone(self.query("DTC_PIDS_B", "42 20 00 80 00 00 00"))

    def test_response(self):
        command = obd.commands.SPEED
        self.car.answer({"010D": "41 0D 30"})
        response = quiet(self.obd.query, command, force=True)
        self.assertFalse(response.is_null())
        self.assertEqual(response.unit, "kilometer_per_hour")
        self.assertEqual(str(response), "48.0 kilometer_per_hour")
        self.car.answer({"010D": lines("NO DATA")})
        response = quiet(self.obd.query, command, force=True)
        self.assertTrue(response.is_null())
        self.assertIsNone(response.unit)
        response = quiet(self.obd.query, obd.commands.ELM_VERSION)
        self.assertEqual(response.unit, "<class 'str'>")

    def test_wrong_length(self):
        self.assertEqual(self.query("SPEED", "41 0D 30 FF FF").magnitude, 48)
        self.assertEqual(self.query("RPM", "41 0C 10").magnitude, 1024)

    def test_imperial_units(self):
        speed = to_imperial(self.query("SPEED", "41 0D 64"))
        self.assertEqual((speed.magnitude, speed.units), (62.14, Unit.mph))
        temperature = to_imperial(self.query("COOLANT_TEMP", "41 05 8C"))
        self.assertEqual((temperature.magnitude, temperature.units),
                         (212, Unit.degF))
        rpm = self.query("RPM", "41 0C 1A F8")
        self.assertIs(to_imperial(rpm), rpm)
        self.assertEqual(to_imperial("text"), "text")


class TroubleCodeTests(ConnectedTestCase):
    def codes(self, name, answer):
        return [code for code, _ in self.query(name, answer)]

    def test_stored(self):
        self.assertEqual(
            self.query("GET_DTC", "43 02 01 43 0A 00"),
            [("P0143", "O2 Sensor Circuit Low Voltage"),
             ("P0A00",
              "Motor Electronics Coolant Temperature Sensor Circuit")])
        self.assertEqual(self.codes("GET_DTC", "43 00"), [])

    def test_several_frames(self):
        self.assertEqual(
            self.codes("GET_DTC", "43 04 01 43 01 96 02 34 03 00"),
            ["P0143", "P0196", "P0234", "P0300"])

    def test_groups(self):
        self.assertEqual(
            self.codes("GET_DTC", "43 03 41 23 9A BC F1 23"),
            ["C0123", "B1ABC", "U3123"])

    def test_pending_and_permanent(self):
        self.assertEqual(
            self.codes("GET_CURRENT_DTC", "47 01 01 71"), ["P0171"])
        self.assertEqual(
            self.codes("GET_PERMANENT_DTC", "4A 01 04 20"), ["P0420"])

    def test_unknown_code(self):
        self.assertEqual(
            self.query("GET_DTC", "43 01 3F FF"), [("P3FFF", "")])

    def test_freeze_frame_code(self):
        self.assertEqual(self.query("FREEZE_DTC", "41 02 03 01"),
                         ("P0301", "Cylinder 1 Misfire Detected"))
        self.assertIsNone(decoders.parse_dtc((0, 0)))

    def test_clear(self):
        self.assertIsNone(self.query("CLEAR_DTC", "44"))
        self.assertIn("04", self.car.requests)


class VehicleInformationTests(ConnectedTestCase):
    def test_vin(self):
        vin = b"WVWZZZ1KZAW000001"
        self.assertEqual(self.query("VIN", "49 02 01 " + vin.hex()), vin)
        # non-CAN layout: three filling bytes before the VIN
        self.assertEqual(self.query("VIN", "49 02 00 00 00" + vin.hex()), vin)
        # wrong number of VINs
        self.assertEqual(self.query("VIN", "49 02 05 " + vin.hex()), vin)

    def test_message_count(self):
        self.assertEqual(self.query("VIN_MESSAGE_COUNT", "49 01 05").magnitude,
                         5)

    def test_calibration_id(self):
        first, second = b"ABCDEFGH12345678", b"JMB*36761500\0\0\0\0"
        self.assertEqual(self.query(
            "CALIBRATION_ID", "49 04 01 " + first.hex()), first)
        self.assertEqual(self.query(
            "CALIBRATION_ID", "49 04 02 " + (second + first).hex()),
            b"JMB*36761500")
        self.assertIsNone(self.query("CALIBRATION_ID", "49 04"))

    def test_cvn(self):
        for answer, expected in (
                ("49 06 02 17 91 BC 82 16 E0 62 BE", "1791bc8216e062be"),
                ("49 06 01 00 00 12 34", "00001234"),
                ("49 06 01 12 34", None)):
            self.assertEqual(self.query("CVN", answer), expected, answer)


class MonitorTests(ConnectedTestCase):
    def test_monitor(self):
        # TID 01, voltage (scaling 0B): 0.365 V, limits from 0 to 0.5 V;
        # TID 05, the same value, but above the limit
        monitor = self.query("MONITOR_O2_B1S1",
                             "46 01 01 0B 01 6D 00 00 01 F4"
                             "   01 05 0B 01 6D 00 00 01 00")
        self.assertEqual(len(monitor), 2)
        test = monitor[1]
        self.assertAlmostEqual(test.value.magnitude, 0.365)
        self.assertTrue(test.passed)
        self.assertIs(monitor["RTL_THRESHOLD_VOLTAGE"], test)
        self.assertFalse(monitor[5].passed)
        first, second = str(monitor).split("\n")
        self.assertRegex(first, r"0\.365 volt \[PASSED\]$")
        self.assertRegex(second, r"\[FAILED\]$")

    def test_missing_results(self):
        monitor = self.query("MONITOR_O2_B1S1", "46 01")
        self.assertEqual((len(monitor), str(monitor)),
                         (0, "No tests to report"))
        self.assertTrue(monitor[1].is_null())
        self.assertFalse(monitor[1].passed)
        self.assertTrue(monitor["NOTHING"].is_null())
        self.assertIsNone(monitor[1.5])

    def test_unknown_test(self):
        monitor = self.query("MONITOR_O2_B1S1",
                             "46 01 EE 0B 01 6D 00 00 01 F4 FF")
        self.assertEqual(monitor[0xEE].name, "Unknown")
        monitor = self.query("MONITOR_O2_B1S1",
                             "46 01 01 7F 01 6D 00 00 01 F4")
        self.assertEqual(len(monitor), 0)  # unknown scaling

    def test_all_scalings(self):
        for scaling, uas in UAS_IDS.items():
            monitor = self.query(
                "MONITOR_O2_B1S1",
                "46 01 01 %02X FF FE 00 00 01 F4" % scaling)
            if scaling == 0x2E:
                self.assertIs(monitor[1].value, True)
                continue
            raw = -2 if scaling & 0x80 else 0xFFFE
            self.assertAlmostEqual(monitor[1].value.magnitude,
                                   raw * uas.scale + uas.offset)


class UnusedDecoderTests(ConnectedTestCase):
    """ helpers which no command uses, with the messages of the car """

    def test_helpers(self):
        self.car.answer({"010D": "41 0D 30"})
        messages = quiet(
            self.obd.query, obd.commands.SPEED, force=True).messages
        self.assertEqual(decoders.noop(messages), b"\x41\x0D\x30")
        self.assertEqual(decoders.hex_to_int("1A"), 26)
        self.assertIsNone(decoders.decode_encoded_string(messages, 17))
        self.assertIsNone(decoders.drop(messages))


if __name__ == "__main__":
    unittest.main()
