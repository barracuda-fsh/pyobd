"""
Warnings of the Sensors tab, without a car.
"""

import unittest

import obd
from obd import Unit
from obd_checks import SensorChecks

C = obd.commands
CLOSED = ("Closed loop, using oxygen sensor feedback to determine fuel mix", "")
OPEN = ("Open loop due to insufficient engine temperature", "")


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.checks = SensorChecks(clock=lambda: self.now)

    def read(self, seconds=60, **sensors):
        """ the same values, once per second """
        units = {"COOLANT_TEMP": Unit.celsius, "RPM": Unit.rpm,
                 "RUN_TIME": Unit.second, "CONTROL_MODULE_VOLTAGE": Unit.volt}
        for _ in range(seconds):
            for name, value in sensors.items():
                if isinstance(value, (int, float)):
                    value = Unit.Quantity(value, units.get(name, Unit.percent))
                self.checks.add(C[name], value)
            self.now += 1

    def text(self, name):
        return self.checks.text(C[name])

    def test_normal(self):
        self.read(RPM=900, FUEL_STATUS=CLOSED, RUN_TIME=3000, COOLANT_TEMP=92,
                  SHORT_FUEL_TRIM_1=3, LONG_FUEL_TRIM_1=-5,
                  CONTROL_MODULE_VOLTAGE=14.1)
        self.assertEqual(self.checks.problems, {})

    def test_too_hot(self):
        self.read(seconds=2, COOLANT_TEMP=118)
        self.assertEqual(self.text("COOLANT_TEMP"), "")  # wait some seconds
        self.read(seconds=5, COOLANT_TEMP=118)
        self.assertEqual(self.text("COOLANT_TEMP"), "Too hot")
        self.read(seconds=1, COOLANT_TEMP=100)
        self.assertEqual(self.text("COOLANT_TEMP"), "")

    def test_not_warming_up(self):
        self.read(RUN_TIME=600, COOLANT_TEMP=50)
        self.assertEqual(self.text("COOLANT_TEMP"), "")
        self.read(RUN_TIME=1300, COOLANT_TEMP=55)
        self.assertEqual(self.text("COOLANT_TEMP"), "Not warming up")

    def test_run_time_not_supported(self):
        self.read(COOLANT_TEMP=20)
        self.assertEqual(self.text("COOLANT_TEMP"), "")

    def test_fuel_trims(self):
        self.read(RPM=900, FUEL_STATUS=CLOSED,
                  SHORT_FUEL_TRIM_1=9, LONG_FUEL_TRIM_1=14,
                  SHORT_FUEL_TRIM_2=-8, LONG_FUEL_TRIM_2=-15)
        self.assertEqual(self.text("LONG_FUEL_TRIM_1"), "Adding fuel, lean?")
        self.assertEqual(self.text("LONG_FUEL_TRIM_2"), "Removing fuel, rich?")
        # one goes against the other
        self.read(RPM=900, FUEL_STATUS=CLOSED,
                  SHORT_FUEL_TRIM_1=-9, LONG_FUEL_TRIM_1=14)
        self.assertEqual(self.text("LONG_FUEL_TRIM_1"), "")

    def test_fuel_trims_not_comparable(self):
        trims = {"SHORT_FUEL_TRIM_1": 10, "LONG_FUEL_TRIM_1": 25}
        for sensors in (
                {"RPM": 900, "FUEL_STATUS": OPEN, **trims},
                {"RPM": 900, "FUEL_STATUS": None, **trims},
                {"RPM": 900, **trims},  # no fuel status
                {"FUEL_STATUS": CLOSED, **trims},  # no RPM
                {"RPM": 900, "FUEL_STATUS": CLOSED, "LONG_FUEL_TRIM_1": 35}):
            self.setUp()
            self.read(**sensors)
            self.assertEqual(self.checks.problems, {}, sensors)

    def test_only_bank_2(self):
        for status, expected in (
                (CLOSED, "Adding fuel, lean?"),
                ((CLOSED[0], CLOSED[0]), "Adding fuel, lean?"),
                ((CLOSED[0], OPEN[0]), "")):
            self.setUp()
            self.read(RPM=900, FUEL_STATUS=status,
                      SHORT_FUEL_TRIM_2=5, LONG_FUEL_TRIM_2=20)
            self.assertEqual(self.text("LONG_FUEL_TRIM_2"), expected)
            self.assertEqual(self.text("LONG_FUEL_TRIM_1"), "")

    def test_engine_off(self):
        self.read(RPM=0, FUEL_STATUS=CLOSED, SHORT_FUEL_TRIM_1=0,
                  LONG_FUEL_TRIM_1=30, CONTROL_MODULE_VOLTAGE=11.9)
        self.assertEqual(self.checks.problems, {})

    def test_low_voltage(self):
        self.read(RPM=900, CONTROL_MODULE_VOLTAGE=11.9)
        self.assertEqual(self.text("CONTROL_MODULE_VOLTAGE"),
                         "Low, not charging?")

    def test_no_answer(self):
        self.read(COOLANT_TEMP=118)
        self.read(seconds=1, COOLANT_TEMP=None)
        self.assertEqual(self.text("COOLANT_TEMP"), "")

    def test_changing_around_the_limit(self):
        for _ in range(3):
            self.read(seconds=3, COOLANT_TEMP=117)
            self.read(seconds=1, COOLANT_TEMP=113)
        self.assertEqual(self.text("COOLANT_TEMP"), "Too hot")
        self.read(seconds=1, COOLANT_TEMP=109)
        self.assertEqual(self.text("COOLANT_TEMP"), "")
        self.read(COOLANT_TEMP=113)  # it didn't reach the limit again
        self.assertEqual(self.text("COOLANT_TEMP"), "")

    def test_wrong_values_far_apart(self):
        self.read(seconds=1, COOLANT_TEMP=118)
        self.now += 60
        self.read(seconds=1, COOLANT_TEMP=118)
        self.assertEqual(self.text("COOLANT_TEMP"), "")

    def test_few_readings(self):
        self.read(seconds=1, COOLANT_TEMP=118)
        self.now += 20
        self.read(seconds=1, COOLANT_TEMP=118)
        self.assertEqual(self.text("COOLANT_TEMP"), "")

    def test_old_values(self):
        self.read(seconds=1, RPM=900)
        self.now += 60  # another tab, which doesn't read this sensor
        self.read(seconds=1, CONTROL_MODULE_VOLTAGE=11.9)
        self.assertEqual(self.checks.problems, {})

    def test_other_values(self):
        self.checks.add(C.VIN, bytearray(b"WVW"))
        self.checks.add(C.O2_SENSORS, ((), (True,)))
        self.assertEqual(self.checks.values, {})


if __name__ == "__main__":
    unittest.main()
