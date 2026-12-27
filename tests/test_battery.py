"""
Battery and alternator check, without a car.
"""

import unittest

from obd_battery import BatteryCheck, START_MIN

RUNNING = [(14.2, 900)] * 110  # 11 seconds


class BatteryTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.check = BatteryCheck(clock=lambda: self.now)

    def read(self, *readings, step=0.1):
        """ (volts, rpm), one for each step in seconds """
        for volts, rpm in readings:
            self.now += step
            self.check.add(volts, rpm)

    def voltages(self):
        return [voltage for voltage, _ in self.check.rows()]

    def results(self):
        return [result.split(":")[0] for _, result in self.check.rows()]

    def test_good(self):
        self.assertEqual(self.voltages(), ["----"] * 3)
        self.assertEqual(self.results(), ["Waiting"] * 3)
        self.read(*[(12.6, 0)] * 10)
        self.assertEqual(self.results(),
                         ["Good", "Start the engine now", "Waiting"])
        # the car doesn't answer while the starter motor turns
        self.read((11.0, 0), (10.2, None), (10.6, None), (10.8, 250))
        self.assertEqual(self.results()[1], "Measuring...")
        self.read((12.1, None), (14.1, 900))
        self.assertEqual(self.results(), ["Good", "Good", "Measuring..."])
        self.read(*RUNNING)
        self.assertEqual(self.voltages(), ["12.6 V", "10.2 V", "14.2 V"])
        self.assertEqual(self.results(), ["Good"] * 3)

    def test_the_engine_does_not_start(self):
        # the battery doesn't recover its voltage
        self.read(*[(12.2, 0)] * 10, *[(7.9, None)] * 5)
        self.assertEqual(self.results()[:2], ["Low", "Low"])
        self.read(*[(11.0, 0)] * 100)
        self.assertEqual(self.voltages(), ["12.2 V", "7.9 V", "----"])
        self.assertEqual(self.results(), ["Low", "Low", "Waiting"])
        # try again
        self.read(*[(7.5, None)] * 5, *[(11.0, 0)] * 10)
        self.assertEqual(self.voltages(), ["12.2 V", "7.5 V", "----"])

    def test_no_answer_during_the_start(self):
        self.read(*[(12.6, 0)] * 10, *[(None, None)] * 30, *RUNNING)
        self.assertEqual(self.voltages(), ["12.6 V", "----", "14.2 V"])
        self.assertEqual(self.results(), ["Good", "Not measured", "Good"])

    def test_only_a_part_of_the_start(self):
        # many readings, but not at the beginning
        self.read(*[(12.6, 0)] * 10, *[(None, None)] * 10,
                  *[(11.4, None)] * 5, *RUNNING)
        self.assertEqual(self.voltages()[1], "11.4 V")
        self.assertEqual(self.results()[1], "Not sure")
        # nor at the end
        self.setUp()
        self.read(*[(12.6, 0)] * 10, *[(11.4, None)] * 5,
                  *[(None, None)] * 10, *RUNNING)
        self.assertEqual(self.results()[1], "Not sure")
        # few of them
        self.setUp()
        self.read(*[(12.6, 0)] * 10, *[(11.4, None)] * 2, *RUNNING)
        self.assertEqual(self.results()[1], "Not sure")
        # a low voltage is enough
        self.setUp()
        self.read(*[(12.6, 0)] * 10, (9.0, None), *RUNNING)
        self.assertEqual(self.results()[1], "Low")

    def test_the_start_does_not_change_the_engine_off_voltage(self):
        self.read(*[(12.4, 0)] * 10, (11.5, 0), *[(10.4, None)] * 5,
                  *[(14.2, 0)] * 5, *RUNNING)  # the RPM is late
        self.assertEqual(self.voltages(), ["12.4 V", "10.4 V", "14.2 V"])
        self.assertEqual(self.results(), ["Good"] * 3)

    def test_lights_on(self):
        self.read(*[(12.6, 0)] * 100, *[(12.1, 0)] * 100)
        self.assertEqual(self.voltages(), ["12.1 V", "----", "----"])

    def test_limits(self):
        for volts, result in ((12.4, "Good"), (12.3, "Low"), (12.0, "Low"),
                              (11.9, "Very low")):
            self.setUp()
            self.read((volts, 0))
            self.assertEqual(self.results()[0], result, volts)
        self.setUp()
        self.read((12.6, 0), *[(START_MIN, None)] * 3, *RUNNING)
        self.assertEqual(self.results()[1], "Good")

    def test_alternator(self):
        for volts, result in ((12.3, "Low"), (13.4, "Low"), (13.5, "Good"),
                              (15.0, "Good"), (15.1, "High")):
            self.setUp()
            self.read(*[(volts, 800)] * 110)
            self.assertEqual(self.results()[2], result, volts)

    def test_connected_with_the_engine_running(self):
        self.read(*RUNNING)
        self.assertEqual(self.results()[:2], [
            "Turn the engine off, and the ignition on", "Waiting"])
        self.read(*[(12.9, 0)] * 10)
        self.assertEqual(self.voltages(), ["12.9 V", "----", "14.2 V"])
        self.assertEqual(self.results()[:2], [
            "Just charged by the alternator", "Start the engine now"])
        self.read(*[(10.5, None)] * 5, *RUNNING)
        self.assertEqual(self.results()[:2], [
            "Just charged by the alternator", "Good"])

    def test_start_again(self):
        self.read((12.5, 0), *[(10.0, None)] * 5, *RUNNING)
        # the alternator charged the battery: keep the first voltage
        self.read(*[(13.1, 0)] * 10)
        self.assertEqual(self.voltages(), ["12.5 V", "10.0 V", "14.2 V"])
        self.read(*[(10.6, None)] * 5, *RUNNING)
        self.assertEqual(self.voltages(), ["12.5 V", "10.6 V", "14.2 V"])

    def test_no_answer(self):
        self.read((None, 0), (None, None))
        self.assertEqual(self.voltages(), ["----"] * 3)
        # one lost answer with the engine running
        self.read((14.0, 900), (14.0, None))
        self.assertEqual(self.voltages(), ["----", "----", "14.0 V"])


if __name__ == "__main__":
    unittest.main()
