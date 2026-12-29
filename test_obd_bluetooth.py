"""
Tests of obd/bluetooth.py with a fake BlueZ on a private D-Bus and an emulated
ELM327. They need Linux, dbus-daemon and jeepney, but no Bluetooth.
"""
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

import obd
from obd import bluetooth
from obd.bluetooth import BlueZ, BluetoothError, make_url, parse_url

try:
    import jeepney
    from jeepney.io.blocking import open_dbus_connection
except ImportError:
    jeepney = None

CONTROLLER = "/org/bluez/hci0"
ELM = "AA:BB:CC:DD:EE:01"
HEADSET = "AA:BB:CC:DD:EE:02"
KEYBOARD = "AA:BB:CC:DD:EE:03"


def elm327(sock):
    """ a car with only PID 0C, behind an ELM327 """
    answers = {"ATZ": "ELM327 v1.5", "ATI": "ELM327 v1.5", "ATDPN": "A6", "ATRV": "12.1V",
               "0100": "7E8 06 41 00 00 10 00 00", "010C": "7E8 04 41 0C 1A F8"}
    line = b""
    try:
        while True:
            byte = sock.recv(1)
            if not byte:
                return
            if byte != b"\r":
                line += byte
                continue
            command, line = line.decode("ascii", "ignore").replace(" ", "").upper(), b""
            answer = answers.get(command) or answers.get(command[:4]) or ("OK" if command[:2] == "AT" else "NO DATA")
            sock.sendall(answer.encode() + b"\r\r>")
    except OSError:
        pass


class FakeBlueZ(threading.Thread):
    """ behaves like bluetoothd for the methods that pyOBD uses """

    def __init__(self):
        super().__init__(daemon=True)
        self.bus = open_dbus_connection(bus="SYSTEM", enable_fds=True)
        self.bus.bus_proxy.RequestName("org.bluez")
        self.bus.bus_proxy.AddMatch("type='signal',member='NameOwnerChanged'")
        self.powered = True
        self.pin = "1234"
        self.channel = None  # asked by the last connection
        self.nearby = {ELM: ("OBDII", bluetooth.SPP_UUID, "audio-headset"),
                       KEYBOARD: ("A keyboard", "00001124-0000-1000-8000-00805f9b34fb", "input-keyboard")}
        self.devices = {}
        self.agents = {}
        self.profiles = {}
        self.links = {}
        self.add(HEADSET, "My headset", "0000110b-0000-1000-8000-00805f9b34fb", "audio-headset", paired=True)

    def path(self, address):
        return CONTROLLER + "/dev_" + address.replace(":", "_")

    def add(self, address, name, uuid, icon, paired=False):
        self.devices[self.path(address)] = {
            "Address": ("s", address), "Alias": ("s", name), "Paired": ("b", paired),
            "Connected": ("b", False), "UUIDs": ("as", [uuid] if paired else [])}
        if icon:  # BlueZ leaves it out for an unknown type
            self.devices[self.path(address)]["Icon"] = ("s", icon)

    def run(self):
        while True:
            try:
                message = self.bus.receive()
                fields = message.header.fields
                member = fields.get(jeepney.HeaderFields.member)
                if member == "NameOwnerChanged" and not message.body[2]:
                    self.client_left(message.body[0])
                elif message.header.message_type == jeepney.MessageType.method_call:
                    path = fields[jeepney.HeaderFields.path]
                    sender = fields[jeepney.HeaderFields.sender]
                    answer = getattr(self, member)(path, sender, *message.body)
                    if isinstance(answer, str):
                        self.bus.send(jeepney.new_error(message, "org.bluez.Error." + answer, "s", (answer,)))
                    else:
                        self.bus.send(jeepney.new_method_return(message, *(answer or (None, ()))))
            except OSError:
                return

    def client_left(self, name):
        self.agents.pop(name, None)
        self.profiles.pop(name, None)
        if name in self.links:
            self.devices.get(self.path(ELM), {})["Connected"] = ("b", False)
        for sock in self.links.pop(name, []):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def call_client(self, name, path, interface, method, signature, body):
        address = jeepney.DBusAddress(path, bus_name=name, interface=interface)
        return self.bus.send_and_get_reply(jeepney.new_method_call(address, method, signature, body), timeout=5)

    # methods of BlueZ

    def GetManagedObjects(self, path, sender):
        objects = {CONTROLLER: {bluetooth.ADAPTER: {"Powered": ("b", self.powered)}}}
        objects.update({path: {bluetooth.DEVICE: properties} for path, properties in self.devices.items()})
        return "a{oa{sa{sv}}}", (objects,)

    def SetDiscoveryFilter(self, path, sender, options):
        assert options == {"Transport": ("s", "bredr")}

    def StartDiscovery(self, path, sender):
        for address, (name, uuid, icon) in self.nearby.items():
            if self.path(address) not in self.devices:
                self.add(address, name, uuid, icon)

    def StopDiscovery(self, path, sender):
        pass

    def RegisterAgent(self, path, sender, agent, capability):
        if sender in self.agents:
            return "AlreadyExists"
        self.agents[sender] = agent

    def UnregisterAgent(self, path, sender, agent):
        del self.agents[sender]

    def Pair(self, path, sender):
        reply = self.call_client(sender, self.agents[sender], "org.bluez.Agent1", "RequestPinCode", "o", (path,))
        if reply.header.message_type == jeepney.MessageType.error or reply.body[0] != self.pin:
            return "AuthenticationFailed"
        self.devices[path]["Paired"] = ("b", True)
        self.devices[path]["UUIDs"] = ("as", [bluetooth.SPP_UUID])

    def RemoveDevice(self, path, sender, device):
        del self.devices[device]

    def RegisterProfile(self, path, sender, profile, uuid, options):
        assert uuid == bluetooth.SPP_UUID and options["Role"] == ("s", "client")
        if self.profiles:
            return "NotPermitted"
        self.profiles[sender] = profile
        self.channel = options.get("Channel", (None, None))[1]

    def ConnectProfile(self, path, sender, uuid):
        ours, theirs = socket.socketpair()
        threading.Thread(target=elm327, args=(ours,), daemon=True).start()
        self.call_client(sender, self.profiles[sender], "org.bluez.Profile1", "NewConnection", "oha{sv}",
                         (path, theirs, {}))
        theirs.close()
        self.links.setdefault(sender, []).append(ours)
        self.devices[path]["Connected"] = ("b", True)


class TestUrl(unittest.TestCase):
    def test_round_trip(self):
        self.assertEqual(parse_url(make_url(ELM.lower())), (ELM, None))
        self.assertEqual(parse_url(make_url(ELM, 2)), (ELM, 2))

    def test_invalid(self):
        for url in ("AUTO", "", "socket://1.2.3.4:5", "bluetooth://AA:BB", "bluetooth://%s?channel=0" % ELM,
                    "bluetooth://%s?channel=31" % ELM, "bluetooth://%s?channel=x" % ELM):
            with self.subTest(url), self.assertRaises(BluetoothError):
                parse_url(url)


class TestDevice(unittest.TestCase):
    def check(self, kind, may_be_adapter, icon=None, paired=False, uuids=(), name="Something"):
        properties = {"Alias": ("s", name), "Paired": ("b", paired), "UUIDs": ("as", list(uuids))}
        if icon:
            properties["Icon"] = ("s", icon)
        device = bluetooth.BluetoothDevice("/", properties)
        self.assertEqual((device.kind, device.may_be_adapter), (kind, may_be_adapter))

    def test_kind(self):
        spp, audio = bluetooth.SPP_UUID, "0000110b-0000-1000-8000-00805f9b34fb"
        self.check("Unknown", True)
        self.check("Serial port", True, uuids=[spp])
        self.check("Serial port", True, paired=True, uuids=[spp])
        self.check("Unknown", False, paired=True, uuids=[audio])
        self.check("Keyboard", False, icon="input-keyboard")
        self.check("Headset", False, icon="audio-headset", paired=True, uuids=[audio])
        # an adapter that reports a wrong type can still be used
        self.check("Headset", True, icon="audio-headset", paired=True)
        self.check("Headset", True, icon="audio-headset", paired=True, uuids=[spp])
        # its name helps to find it before the pairing, but not after, when its services are known
        for name in ("OBDII", "OBDLink MX+", "ELM327", "Android-Vlink", "V-LINK", "KONNWEI"):
            self.check("Headset", True, icon="audio-headset", name=name)
        self.check("Headset", False, icon="audio-headset", name="OBDII", paired=True, uuids=[audio])


class TestSystemSettings(unittest.TestCase):
    def test_windows(self):
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(os, "startfile", create=True) as start:
            bluetooth.open_system_settings()
        start.assert_called_once_with("ms-settings:bluetooth")

    def test_macos(self):
        with mock.patch.object(sys, "platform", "darwin"), mock.patch.object(subprocess, "run") as run:
            bluetooth.open_system_settings()
        self.assertEqual(run.call_args[0][0], ["open", "x-apple.systempreferences:com.apple.BluetoothSettings"])


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("dbus-daemon") and jeepney,
                     "needs Linux, dbus-daemon and jeepney")
class TestBlueZ(unittest.TestCase):
    def setUp(self):
        daemon = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"],
                                  stdout=subprocess.PIPE, text=True)
        self.addCleanup(daemon.stdout.close)
        self.addCleanup(daemon.wait)
        self.addCleanup(daemon.terminate)
        old = os.environ.get("DBUS_SYSTEM_BUS_ADDRESS")
        os.environ["DBUS_SYSTEM_BUS_ADDRESS"] = daemon.stdout.readline().strip()
        self.addCleanup(lambda: os.environ.pop("DBUS_SYSTEM_BUS_ADDRESS") if old is None
                        else os.environ.update(DBUS_SYSTEM_BUS_ADDRESS=old))
        self.fake = FakeBlueZ()
        self.fake.start()

    def pair(self):
        with BlueZ() as bluez:
            bluez.pair(ELM)

    def test_scan_pair_unpair(self):
        with BlueZ() as bluez:
            self.assertEqual([d.address for d in bluez.devices()], [HEADSET])
            self.assertFalse(bluez.devices()[0].may_be_adapter)
            # another device with a serial port, like a car stereo, doesn't come before the adapter
            self.fake.add("AA:BB:CC:DD:EE:04", "A stereo", bluetooth.SPP_UUID, "audio-headset")
            self.fake.devices[self.fake.path("AA:BB:CC:DD:EE:04")]["UUIDs"] = ("as", [bluetooth.SPP_UUID])
            self.assertEqual([d.name for d in bluez.scan(0)], ["OBDII", "A stereo", "My headset", "A keyboard"])
            found = {d.address: d for d in bluez.devices()}
            self.assertFalse(found[ELM].paired)
            bluez.pair(ELM)
            device = next(d for d in bluez.devices() if d.address == ELM)
            self.assertTrue(device.paired and device.may_be_adapter)
            bluez.unpair(ELM)
            self.assertNotIn(ELM, [d.address for d in bluez.devices()])

    def test_wrong_pin_then_right_pin(self):
        with BlueZ() as bluez:
            with self.assertRaisesRegex(BluetoothError, "PIN"):
                bluez.pair(ELM, "0000")
            bluez.pair(ELM, "1234")

    def test_bluetooth_off(self):
        self.fake.powered = False
        with BlueZ() as bluez, self.assertRaisesRegex(BluetoothError, "turned off"):
            bluez.devices()

    def test_no_bluetooth_service(self):
        self.fake.bus.sock.shutdown(socket.SHUT_RDWR)
        time.sleep(0.2)
        with BlueZ() as bluez, self.assertRaisesRegex(BluetoothError, "isn't running"):
            bluez.devices()

    def test_car(self):
        self.pair()
        for channel in (None, 2):
            with self.subTest(channel=channel):
                connection = obd.OBD(make_url(ELM, channel), check_voltage=False, fast=False)
                try:
                    self.assertEqual(connection.status(), obd.OBDStatus.CAR_CONNECTED)
                    self.assertEqual(connection.query(obd.commands.RPM).value.magnitude, 1726)
                    self.assertEqual(self.fake.channel, channel)
                    with BlueZ() as bluez:
                        self.assertTrue(next(d for d in bluez.devices() if d.address == ELM).connected)
                finally:
                    connection.close()
                time.sleep(0.2)
                self.assertEqual(self.fake.profiles, {})  # nothing left open

    def test_not_paired(self):
        with BlueZ() as bluez:
            bluez.scan(0)
        self.assertEqual(obd.OBD(make_url(ELM)).status(), obd.OBDStatus.NOT_CONNECTED)

    def test_port_in_use(self):
        self.pair()
        with BlueZ() as first, BlueZ() as second:
            first.connect(ELM).close()
            with self.assertRaisesRegex(BluetoothError, "Another program"):
                second.connect(ELM)


if __name__ == "__main__":
    unittest.main()
