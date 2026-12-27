import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from obd_record import FORMAT_NAME, export_csv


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
        self.assertIn(",", second[3])

    def test_protect_files(self):
        self.destination.write_text("keep")
        with self.assertRaises(FileExistsError):
            export_csv(self.source, self.destination)
        self.assertEqual(self.destination.read_text(), "keep")
        with self.assertRaises(ValueError):
            export_csv(self.source, self.source, overwrite=True)
