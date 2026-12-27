#!/usr/bin/env python
###########################################################################
# obd_record.py
#
# Sensor recording and replay for pyOBD.
#
# RECORD: SensorRecorder writes every OBD response it is given to a .prec file
# (plain JSON inside).
# Responses are stored as the raw ECU messages (not decoded values), so a
# replay runs them through the very same decoders as a live car and every
# tab (sensors, graphs, tests, freeze frame) sees identical value types.
#
# REPLAY: ReplayOBD reads such a file and pretends to be an obd.OBD
# connection. Commands that are not in the file answer "no data", so the GUI
# only offers the sensors and graphs that were recorded.
#
# File layout (version 1):
# {
#   "format": "pyobd-recording", "version": 1,
#   "created": "...", "protocol": "...", "port": "...", "elm_version": "...",
#   "started": "...",   # clock time of the first frame (t = 0); missing in older files
#   "static": { "<COMMAND NAME>": [message, ...], ... },   # read once at start
#   "frames": [ {"t": 0.0, "data": {"<COMMAND NAME>": [message, ...], ...}}, ...]
# }
# message = {"ecu": int, "can": bool, "num_frames": int, "data": "<hex>", "raw": ["<frame line>", ...]}
#
# The file is written as it goes, so a recording cut short (crash, power
# loss, os._exit) is still readable: the loader closes the JSON itself.
#
# This file is part of pyOBD (GPL v2 or later, see COPYING).
###########################################################################

import csv
from pathlib import Path
import json
import threading
import time
import datetime

import obd
from obd.OBDResponse import OBDResponse, Status
from obd.protocols.protocol import Message, Frame
from obd.utils import OBDStatus

FORMAT_NAME = "pyobd-recording"
FORMAT_VERSION = 1

# Replay never shows frames faster than this (seconds between frames).
REPLAY_MIN_FRAME_DELAY = 0.1
# 1.0 = real time as recorded, 2.0 = twice as fast, 0.5 = half speed.
REPLAY_SPEED = 1.0


def encode_messages(messages):
    """ OBD messages -> JSON-safe list """
    out = []
    for m in messages:
        out.append({
            "ecu": int(m.ecu),
            "can": bool(m.can),
            "num_frames": int(m.num_frames),
            "data": bytes(m.data).hex(),
            "raw": [str(f.raw) for f in m.frames],
        })
    return out


def decode_messages(items):
    """ JSON list -> fresh OBD messages (fresh, because decoders may modify them) """
    messages = []
    for item in items:
        m = Message([Frame(raw) for raw in item.get("raw", [])])
        m.ecu = item.get("ecu", 0)
        m.can = item.get("can", False)
        m.num_frames = item.get("num_frames", len(m.frames))
        m.data = bytearray.fromhex(item.get("data", ""))
        messages.append(m)
    return messages


class SensorRecorder:
    """ Streams a recording to disk. Call close() when done. """

    def __init__(self, path, info=None):
        self.path = path
        self.start = None
        self.frame_count = 0
        self._static = {}
        self._fh = open(path, "w", encoding="utf-8")
        header = {
            "format": FORMAT_NAME,
            "version": FORMAT_VERSION,
            "created": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        header.update(info or {})
        # write header fields, leave the object open for "static" and "frames"
        self._fh.write(json.dumps(header)[:-1])
        self._header_open = True
        self._frames_open = False

    def add_static(self, command, response):
        """ responses read once (VIN, DTCs, freeze frame...); written before the first frame """
        if response is not None and response.messages:
            self._static[command.name] = encode_messages(response.messages)

    def _open_frames(self, started=None):
        if started is not None:
            started = datetime.datetime.fromtimestamp(started).isoformat(timespec="milliseconds")
            self._fh.write(', "started": ' + json.dumps(started))
        self._fh.write(', "static": ' + json.dumps(self._static) + ', "frames": [\n')
        self._fh.flush()
        self._header_open = False
        self._frames_open = True

    def add_frame(self, responses, t=None):
        """ responses: dict {OBDCommand: OBDResponse} read in one pass """
        now = time.time() if t is None else t
        if self._header_open:
            self._open_frames(now)
        if self.start is None:
            self.start = now
        data = {}
        for command, response in responses.items():
            if response is not None and response.messages:
                data[command.name] = encode_messages(response.messages)
        frame = {"t": round(now - self.start, 3), "data": data}
        if self.frame_count:
            self._fh.write(",\n")
        self._fh.write(json.dumps(frame))
        self._fh.flush()
        self.frame_count += 1

    def close(self):
        if self._fh is None:
            return
        if self._header_open:
            self._open_frames()
        self._fh.write("\n]}\n")
        self._fh.close()
        self._fh = None


def load_recording(path):
    """ Loads a recording; repairs one that was cut off before close() """
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    try:
        rec = json.loads(text)
    except ValueError:
        rec = None
        # cut short: drop a half-written last frame, then close the JSON
        body = text.rstrip()
        for _ in range(3):
            try:
                rec = json.loads(body.rstrip().rstrip(",") + "\n]}")
                break
            except ValueError:
                cut = body.rfind("\n")
                if cut < 0:
                    break
                body = body[:cut]
        if rec is None:
            raise ValueError("Not a readable pyOBD recording: " + str(path))
    if rec.get("format") != FORMAT_NAME:
        raise ValueError("Not a pyOBD recording: " + str(path))
    rec.setdefault("static", {})
    rec.setdefault("frames", [])
    if not rec["frames"]:
        raise ValueError("The recording has no sensor frames: " + str(path))
    return rec


def csv_value(value):
    """ decoded sensor value -> number or readable text for one CSV cell """
    if isinstance(value, Status):  # same text as the Sensors tab
        return (f"MIL ON: {value.MIL}, DTC Count: {value.DTC_count}, Ignition type: {value.ignition_type}, "
                f"Misfire monitoring complete: {value.MISFIRE_MONITORING.complete}")
    if isinstance(value, tuple):
        if value and isinstance(value[0], tuple):  # O2 sensors present, by bank (bank 0 is unused)
            present = [f"B{bank}S{number}" for bank, sensors in enumerate(value)
                       for number, fitted in enumerate(sensors, 1) if fitted]
            return ", ".join(present) or "none"
        return "; ".join(str(part) for part in value if part)  # e.g. fuel systems 1 and 2
    return getattr(value, "magnitude", value)


def export_csv(recording, destination, overwrite=False):
    if overwrite and Path(destination).exists() and Path(recording).samefile(destination):
        raise ValueError("Choose a destination different from the recording")
    frames = load_recording(recording)["frames"]
    columns = {}
    sensors = {cmd.name: cmd for cmd in obd.commands[1] if cmd and cmd.command not in SKIP_SENSORS}
    sensors["ELM_VOLTAGE"] = obd.commands.ELM_VOLTAGE
    for frame in frames:
        for name, items in frame["data"].items():
            if name in columns or name not in sensors or not items:
                continue
            value = sensors[name](decode_messages(items)).value
            if value is not None:
                columns[name] = f"{name} [{value.units}]" if hasattr(value, "units") else name

    with open(destination, "w" if overwrite else "x", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["elapsed_seconds", *columns.values()])
        for frame in frames:
            row = [frame["t"]]
            for name in columns:
                items = frame["data"].get(name)
                value = sensors[name](decode_messages(items)).value if items else None
                row.append(csv_value(value))
            writer.writerow(row)


class _ReplayInterface:
    """ stands in for obd.elm327.ELM327 where pyobd.py reads it """

    def __init__(self, rec):
        self._baud = rec.get("baudrate", 0)

    def baudrate(self):
        return self._baud


class ReplayOBD:
    """ Looks like obd.OBD to pyobd.py, but answers from a recording.

    Call next_frame() once per GUI loop: it waits until the next frame is
    due (recorded timing, never faster than REPLAY_MIN_FRAME_DELAY) and then
    makes it current. After the last frame it returns False (loop=False) or
    starts over (loop=True).
    """

    def __init__(self, path, speed=REPLAY_SPEED, min_delay=REPLAY_MIN_FRAME_DELAY, loop=True):
        self.path = path
        self.rec = load_recording(path)
        self.frames = self.rec["frames"]
        self.static = self.rec["static"]
        self.speed = speed if speed > 0 else 1.0
        self.min_delay = min_delay
        self.loop = loop
        self.index = 0
        self._due = None
        self._lock = threading.Lock()
        self._closed = False
        # files without "started" only know when recording began, which is a few
        # seconds before the first frame (DTCs etc. are read in between)
        try:
            self._started = datetime.datetime.fromisoformat(self.rec.get("started") or self.rec.get("created"))
        except (TypeError, ValueError):
            self._started = None
        self.interface = _ReplayInterface(self.rec)

        names = set(self.static)
        for f in self.frames:
            names.update(f["data"])
        self.supported_commands = set()
        for name in names:
            if name in obd.commands:
                self.supported_commands.add(obd.commands[name])

    # --- replay control -------------------------------------------------
    def next_frame(self):
        """ wait for the next frame and make it current; False when finished """
        if self._closed:
            return False
        now = time.time()
        if self._due is None:  # first call shows frame 0 straight away
            self._due = now
            return True
        nxt = self.index + 1
        if nxt >= len(self.frames):
            if not self.loop:
                return False
            nxt = 0
            gap = self.min_delay
        else:
            gap = (self.frames[nxt]["t"] - self.frames[self.index]["t"]) / self.speed
        self._due += max(gap, self.min_delay)
        if self._due < now - 1.0:  # GUI fell behind (tab switch etc.): don't rush to catch up
            self._due = now
        wait = self._due - now
        if wait > 0:
            time.sleep(wait)
        with self._lock:
            self.index = nxt
        return True

    def position(self):
        return self.index + 1, len(self.frames), self.frames[self.index]["t"]

    def recorded_at(self):
        """ date and time at which the current frame was recorded, None if the file doesn't say """
        if self._started is None:
            return None
        return self._started + datetime.timedelta(seconds=self.frames[self.index]["t"])

    # --- obd.OBD API used by pyobd.py ----------------------------------------
    def query(self, cmd, force=False):
        with self._lock:
            items = self.frames[self.index]["data"].get(cmd.name)
        if items is None:
            items = self.static.get(cmd.name)
        if items is None or self._closed:
            return OBDResponse()
        return cmd(decode_messages(items))

    def supports(self, cmd):
        return cmd in self.supported_commands

    def status(self):
        return OBDStatus.NOT_CONNECTED if self._closed else OBDStatus.CAR_CONNECTED

    def is_connected(self):
        return not self._closed

    def protocol_name(self):
        return "REPLAY: " + str(self.rec.get("protocol", "unknown"))

    def protocol_id(self):
        return str(self.rec.get("protocol_id", ""))

    def port_name(self):
        return "REPLAY: " + str(self.path)

    def close(self):
        self._closed = True


class ReplayConnection:
    """ stands in for obd_io.OBDConnection (pyobd.py uses .connection) """

    def __init__(self, path):
        self.connection = ReplayOBD(path, loop=False)  # stop and disconnect at the end

    def close(self):
        self.connection.close()


# commands read once at the start of a recording (not every frame)
def static_commands():
    cmds = [obd.commands.ELM_VERSION, obd.commands.VIN,
            obd.commands.GET_DTC, obd.commands.FREEZE_DTC]
    for c in obd.commands[2]:  # freeze frame data
        if c and not c.name.startswith("DTC_PIDS_"):
            cmds.append(c)
    for n in range(1, 13):  # misfire monitors for the Tests tab
        cmds.append(obd.commands["MONITOR_MISFIRE_CYLINDER_" + str(n)])
    return cmds


# mode 01 PIDs that are only "which PIDs are supported" bitmaps
SKIP_SENSORS = (b"0100", b"0120", b"0140", b"0160", b"0180", b"01A0", b"01C0")


def find_sensors(connection):
    """ every mode 01 sensor that answers, plus the adapter voltage """
    sensors = []
    for c in obd.commands[1]:
        if not c or c.command in SKIP_SENSORS:
            continue
        r = connection.query(c)
        if r.value is not None or c.command == b"0103":
            sensors.append(c)
    sensors.append(obd.commands.ELM_VOLTAGE)
    return sensors


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Export a pyOBD recording to CSV.")
    parser.add_argument("recording", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        overwrite = args.destination.exists()
        if overwrite and input(f"Overwrite {args.destination}? [y/N] ").lower() != "y":
            parser.exit(1, "Export cancelled.\n")
        export_csv(args.recording, args.destination, overwrite)
    except (OSError, ValueError, EOFError) as error:
        parser.error(str(error))
