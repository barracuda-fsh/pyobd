""" Recording the answers of the car, and replaying them. """

import json
import os
import tempfile
import time

import obd
import obd_record
from obd_record import ReplayConnection, ReplayOBD, SensorRecorder

from tests.base import ConnectedTestCase, quiet
from tests.car import lines

C = obd.commands
START = 1700000000  # time of the first frame


class RecordingTests(ConnectedTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "test.prec")

    def ask(self, *commands):
        return {c: quiet(self.obd.query, c, force=True) for c in commands}

    def record(self, frames=3, close=True):
        """ the speed is 10, 20, 30... km/h, one frame every 0.2 seconds """
        recorder = SensorRecorder(self.path, {
            "protocol": self.obd.protocol_name(), "protocol_id": "6",
            "baudrate": 38400})
        for command, response in self.ask(C.VIN, C.GET_DTC, C.CVN).items():
            recorder.add_static(command, response)
        recorder.add_static(C.RPM, None)
        for n in range(frames):
            self.car.answer({"010D": "41 0D %02X" % (10 * (n + 1))})
            recorder.add_frame(
                {**self.ask(C.SPEED, C.COOLANT_TEMP), C.RPM: None},
                START + n * 0.2)
        if close:
            recorder.close()
            recorder.close()  # no effect
        else:
            recorder._fh.close()
        self.assertEqual(recorder.frame_count, frames)
        return self.path

    def test_replay(self):
        vin, cvn = self.query("VIN"), self.query("CVN")
        replay = ReplayOBD(self.record(), speed=2, min_delay=0.05, loop=False)
        self.assertTrue(replay.is_connected())
        self.assertEqual(replay.status(), "Car Connected")
        self.assertEqual(replay.protocol_name(),
                         "REPLAY: ISO 15765-4 (CAN 11/500)")
        self.assertEqual(replay.protocol_id(), "6")
        self.assertEqual(replay.port_name(), "REPLAY: " + self.path)
        self.assertEqual(replay.interface.baudrate(), 38400)
        self.assertTrue(replay.supports(C.SPEED))
        self.assertFalse(replay.supports(C.RPM))

        speeds, start = [], time.time()
        while replay.next_frame():
            speeds.append(replay.query(C.SPEED).value.magnitude)
            self.assertIn(replay.query(C.VIN).value, (vin, *self.vins()))
        self.assertEqual(speeds, [10, 20, 30])
        self.assertGreater(time.time() - start, 0.15)  # 0.4 s, 2 times faster
        self.assertEqual(replay.position(), (3, 3, 0.4))
        self.assertEqual(replay.recorded_at().timestamp(),
                         START + 0.4)
        self.assertEqual(replay.query(C.CVN).value, cvn)
        self.assertTrue(replay.query(C.RPM).is_null())
        replay.close()
        self.assertFalse(replay.next_frame())
        self.assertFalse(replay.is_connected())
        self.assertEqual(replay.status(), "Not Connected")
        self.assertTrue(replay.query(C.SPEED).is_null())

    def vins(self):
        # the car of the emulator has several VINs, in turn
        return [self.query("VIN") for _ in range(3)]

    def test_loop(self):
        replay = ReplayOBD(self.record(2), speed=0, min_delay=0.01)
        positions = []
        for _ in range(3):
            replay.next_frame()
            positions.append(replay.position()[0])
        self.assertEqual(positions, [1, 2, 1])
        # the GUI was busy for some time
        replay._due -= 5
        replay.next_frame()
        self.assertAlmostEqual(replay._due, time.time(), 0)

    def test_recording_without_date(self):
        replay = ReplayOBD(self.record(1))
        self.assertIsNotNone(replay.recorded_at())
        with open(self.path) as file:
            recording = json.load(file)
        del recording["started"], recording["created"]
        with open(self.path, "w") as file:
            json.dump(recording, file)
        self.assertIsNone(ReplayOBD(self.path).recorded_at())

    def test_connection(self):
        connection = ReplayConnection(self.record())
        self.assertFalse(connection.connection.loop)
        connection.close()
        self.assertFalse(connection.connection.is_connected())

    def test_interrupted_recording(self):
        path = self.record(3, close=False)
        self.assertEqual(len(obd_record.load_recording(path)["frames"]), 3)
        with open(path) as file:
            text = file.read()
        with open(path, "w") as file:
            file.write(text[:-20])  # half of the last frame is missing
        self.assertEqual(len(obd_record.load_recording(path)["frames"]), 2)

    def test_wrong_files(self):
        path = self.record(0)
        with self.assertRaisesRegex(ValueError, "no sensor frames"):
            obd_record.load_recording(path)
        for text, message in (("not JSON", "Not a readable"),
                              ("a\nb\nc\nd\ne", "Not a readable"),
                              (json.dumps({"x": 1}), "Not a pyOBD recording")):
            with open(path, "w") as file:
                file.write(text)
            with self.assertRaisesRegex(ValueError, message):
                obd_record.load_recording(path)

    def test_supported_pids_are_not_recorded(self):
        names = [c.name for c in obd_record.static_commands()]
        self.assertNotIn("DTC_PIDS_B", names)

    def test_sensors_to_record(self):
        names = [c.name for c in obd_record.static_commands()]
        self.assertIn("VIN", names)
        self.assertIn("DTC_RPM", names)
        self.assertIn("MONITOR_MISFIRE_CYLINDER_12", names)

        self.car.answer({"010D": lines("NO DATA")})
        self.car.requests.clear()
        sensors = quiet(obd_record.find_sensors, self.obd)
        self.assertIn(C.RPM, sensors)
        self.assertNotIn(C.SPEED, sensors)
        self.assertEqual(sensors[-1], C.ELM_VOLTAGE)
        self.assertNotIn("0120", self.car.requests)
