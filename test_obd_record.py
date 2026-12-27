import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import obd
from obd_record import FORMAT_NAME, csv_value, decode_messages, export_csv


def reading(data):
    return [{"ecu": 2, "data": data, "raw": [data]}]


class TestExport(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "drive.prec"
        self.destination = self.source.with_suffix(".csv")
        self.source.write_text(json.dumps({
            "format": FORMAT_NAME,
            "static": {"VIN": reading("490201")},
            "frames": [
                {"t": 0, "data": {"SPEED": reading("410d00")}},
                {"t": 0.625, "data": {"SPEED": reading("410d24"), "RPM": reading("410c0fa1"),
                                      "FUEL_STATUS": reading("41030100")}},
            ],
        }), encoding="utf-8")

    def test_export_frames(self):
        export_csv(self.source, self.destination)
        with self.destination.open(encoding="utf-8", newline="") as f:
            header, first, second = csv.reader(f)
        self.assertEqual(header, ["elapsed_seconds", "SPEED [kilometer_per_hour]",
                                  "RPM [revolutions_per_minute]", "FUEL_STATUS"])
        self.assertEqual(first, ["0", "0.0", "", ""])
        self.assertEqual(second[:3], ["0.625", "36.0", "1000.25"])
        self.assertEqual(second[3], "Open loop due to insufficient engine temperature")

    def test_readable_text(self):
        for name, data, expected in [
            ("STATUS", "410183076500", "MIL ON: True, DTC Count: 3, Ignition type: spark, "
                                       "Misfire monitoring complete: True"),
            ("FUEL_STATUS", "41030201", "Closed loop, using oxygen sensor feedback to determine fuel mix; "
                                        "Open loop due to insufficient engine temperature"),
            ("O2_SENSORS", "411303", "B1S1, B1S2"),
            ("O2_SENSORS", "411391", "B1S1, B2S1, B2S4"),
            ("O2_SENSORS", "411300", "none"),
            ("O2_SENSORS_ALT", "411d87", "B1S1, B1S2, B2S1, B4S2"),
        ]:
            with self.subTest(name=name, data=data):
                value = obd.commands[name](decode_messages(reading(data))).value
                self.assertEqual(csv_value(value), expected)

    def test_protect_files(self):
        self.destination.write_text("keep")
        with self.assertRaises(FileExistsError):
            export_csv(self.source, self.destination)
        self.assertEqual(self.destination.read_text(), "keep")
        with self.assertRaises(ValueError):
            export_csv(self.source, self.source, overwrite=True)
