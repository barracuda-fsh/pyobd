"""
Bluetooth ELM327 adapters on Linux, without rfcomm, sudo or /dev/rfcomm0.

BlueZ, the Bluetooth service of Linux, does the work and is
controlled over D-Bus:

    with BlueZ() as bluez:
        bluez.scan(10)
        bluez.pair("AA:BB:CC:DD:EE:FF", pin="1234")
        bluez.unpair("AA:BB:CC:DD:EE:FF")

A paired adapter is opened like a serial port, with an address instead of a
device name. BlueZ asks the adapter for the RFCOMM channel, unless one is given:

    obd.OBD("bluetooth://AA:BB:CC:DD:EE:FF")
    obd.OBD("bluetooth://AA:BB:CC:DD:EE:FF?channel=2")

On Windows and macOS the system creates a serial port for a paired adapter, so
open_system_settings() is enough there.
"""

import os
import re
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlsplit

import serial
from serial.urlhandler import protocol_socket

URL_SCHEME = "bluetooth://"
SPP_UUID = "00001101-0000-1000-8000-00805f9b34fb"  # Serial Port Profile

BLUEZ = "org.bluez"
ADAPTER = "org.bluez.Adapter1"
DEVICE = "org.bluez.Device1"
OBJECT_PATH = "/org/pyobd/bluetooth"

FIND_TIMEOUT = 15  # seconds to look for an adapter that BlueZ doesn't know
CALL_TIMEOUT = 15
SLOW_CALL_TIMEOUT = 60  # pairing and connecting wait for the adapter

ERRORS = {
    "org.bluez.Error.AuthenticationFailed": "The adapter refused the PIN",
    "org.bluez.Error.AuthenticationRejected": "The adapter refused the pairing",
    "org.bluez.Error.AuthenticationCanceled": "The pairing was cancelled",
    "org.bluez.Error.AuthenticationTimeout": "The adapter didn't answer in time",
    "org.bluez.Error.ConnectionAttemptFailed": "Can't reach the adapter. Is it plugged in, and the ignition on?",
    "org.bluez.Error.NotReady": "Bluetooth is turned off",
    "org.freedesktop.DBus.Error.ServiceUnknown": "The Bluetooth service (bluetoothd) isn't running",
    "org.freedesktop.DBus.Error.AccessDenied": "This user isn't allowed to use Bluetooth",
}


# BlueZ gives the type of a device as the name of an icon
KINDS = {
    "audio-card": "Speaker",
    "audio-headphones": "Headphones",
    "audio-headset": "Headset",
    "camera-photo": "Camera",
    "camera-video": "Camera",
    "computer": "Computer",
    "input-gaming": "Game controller",
    "input-keyboard": "Keyboard",
    "input-mouse": "Mouse",
    "input-tablet": "Tablet",
    "multimedia-player": "Media player",
    "network-wireless": "Network",
    "phone": "Phone",
    "printer": "Printer",
    "scanner": "Scanner",
    "video-display": "Screen",
}

# usual names of the adapters, because some of them report a wrong type, like headset
ADAPTER_NAME = re.compile(r"obd|elm ?327|v-?link|konnwei", re.IGNORECASE)


class BluetoothError(serial.SerialException):
    """ a SerialException, so that the callers of pyserial already handle it """

    def __init__(self, message, name=""):
        super().__init__(message)
        self.name = name


class BluetoothDevice:
    def __init__(self, path, properties):
        def get(key, default):
            return properties.get(key, (None, default))[1]

        self.path = path
        self.address = get("Address", "").upper()
        self.name = get("Alias", "") or self.address
        self.paired = get("Paired", False)
        self.connected = get("Connected", False)
        self.uuids = [uuid.lower() for uuid in get("UUIDs", [])]
        self._known_kind = KINDS.get(get("Icon", ""))

    @property
    def kind(self):
        """ the type of device, to show to the user """
        return self._known_kind or ("Serial port" if SPP_UUID in self.uuids else "Unknown")

    @property
    def named_like_adapter(self):
        return ADAPTER_NAME.search(self.name) is not None

    @property
    def may_be_adapter(self):
        """ False for headsets, keyboards... """
        if SPP_UUID in self.uuids:
            return True
        if self.paired:  # then its services are known, but maybe not yet just after the pairing
            return not self.uuids
        return self._known_kind is None or self.named_like_adapter


def open_system_settings():
    """ opens the Bluetooth settings of Windows or macOS """
    if sys.platform == "win32":
        os.startfile("ms-settings:bluetooth")
    elif sys.platform == "darwin":
        subprocess.run(["open", "x-apple.systempreferences:com.apple.BluetoothSettings"], check=True)
    else:
        raise OSError("not supported on " + sys.platform)


def make_url(address, channel=None):
    return URL_SCHEME + address.upper() + ("?channel=%d" % channel if channel else "")


def parse_url(url):
    """ returns (address, channel), channel is None if BlueZ must find it """
    parts = urlsplit(url)
    address = parts.netloc.upper()
    if not url.lower().startswith(URL_SCHEME) or not re.fullmatch(r"([0-9A-F]{2}:){5}[0-9A-F]{2}", address):
        raise BluetoothError("Expected bluetooth://AA:BB:CC:DD:EE:FF[?channel=1..30], not " + url)
    channel = parse_qs(parts.query).get("channel", [None])[0]
    if channel is None:
        return address, None
    if not channel.isdecimal() or not 1 <= int(channel) <= 30:
        raise BluetoothError("The RFCOMM channel must be between 1 and 30, not " + channel)
    return address, int(channel)


class BlueZ:
    """
    A connection to BlueZ. Everything blocks, and one instance must not be used
    by several threads at the same time.
    """

    def __init__(self):
        try:
            import jeepney
            from jeepney.io.blocking import open_dbus_connection
        except ImportError:
            raise BluetoothError("The Python package 'jeepney' is needed for Bluetooth: pip install jeepney") from None
        self._j = jeepney
        try:
            self._bus = open_dbus_connection(bus="SYSTEM", enable_fds=True)
        except Exception as e:  # no D-Bus, or not on Linux
            raise BluetoothError("Can't connect to the system D-Bus: %s" % e) from e

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        """ also closes the links opened with connect(), and stops scanning """
        self._bus.close()

    # ---- D-Bus ----

    def _call(self, path, interface, method, signature=None, body=(), timeout=CALL_TIMEOUT, handler=None):
        """ BlueZ may call us back before it replies: handler(method, body) gives the (signature, body) to answer """
        j = self._j
        serial_number = next(self._bus.outgoing_serial)
        address = j.DBusAddress(path, bus_name=BLUEZ, interface=interface)
        deadline = time.monotonic() + timeout
        try:
            self._bus.send(j.new_method_call(address, method, signature, body), serial=serial_number)
            while True:
                message = self._bus.receive(timeout=max(0, deadline - time.monotonic()))
                fields = message.header.fields
                kind = message.header.message_type
                if kind == j.MessageType.method_call:
                    self._answer(message, handler)
                elif fields.get(j.HeaderFields.reply_serial) == serial_number:
                    if kind == j.MessageType.error:
                        name = fields.get(j.HeaderFields.error_name, "")
                        detail = message.body[0] if message.body else name
                        raise BluetoothError(ERRORS.get(name, "Bluetooth: %s" % detail), name)
                    return message.body
        except TimeoutError:
            raise BluetoothError("The Bluetooth service didn't answer in time") from None
        except OSError as e:
            if isinstance(e, BluetoothError):
                raise
            raise BluetoothError("Lost the connection to the Bluetooth service: %s" % e) from e

    def _answer(self, message, handler):
        j = self._j
        answer = None
        if handler:
            answer = handler(message.header.fields.get(j.HeaderFields.member), message.body)
        if answer is None:
            reply = j.new_error(message, "org.bluez.Error.Rejected")
        else:
            reply = j.new_method_return(message, *answer)
        self._bus.send(reply)

    def _objects(self):
        return self._call("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")[0]

    def _adapter(self):
        """ the Bluetooth controller of the computer """
        controllers = {path: interfaces[ADAPTER] for path, interfaces in self._objects().items()
                       if ADAPTER in interfaces}
        if not controllers:
            raise BluetoothError("This computer has no Bluetooth, or it is disabled")
        for path, properties in sorted(controllers.items()):
            if properties.get("Powered", (None, False))[1]:
                return path
        raise BluetoothError("Bluetooth is turned off")

    # ---- devices ----

    def devices(self):
        """ the devices known by BlueZ: the paired ones, and the ones found by a recent scan; possible adapters first """
        controller = self._adapter()
        found = [BluetoothDevice(path, interfaces[DEVICE]) for path, interfaces in self._objects().items()
                 if DEVICE in interfaces and path.startswith(controller + "/")]
        return sorted(found, key=lambda device: (not device.may_be_adapter, not device.named_like_adapter,
                                                 not device.paired, device.name.lower()))

    def scan(self, seconds, on_devices=None, until=None):
        """ search for devices; until(devices) can end the search earlier """
        controller = self._adapter()
        # classic Bluetooth only: a BLE adapter has no serial port
        self._call(controller, ADAPTER, "SetDiscoveryFilter", "a{sv}", ({"Transport": ("s", "bredr")},))
        self._call(controller, ADAPTER, "StartDiscovery")
        try:
            end = time.monotonic() + seconds
            while True:
                devices = self.devices()
                if on_devices:
                    on_devices(devices)
                if (until and until(devices)) or time.monotonic() >= end:
                    return devices
                time.sleep(min(1, seconds))
        finally:
            try:
                self._call(controller, ADAPTER, "StopDiscovery")
            except BluetoothError:
                pass  # it also stops when we close the connection

    def _find(self, address, search=False):
        def match(devices):
            return next((device for device in devices if device.address == address.upper()), None)

        device = match(self.devices())
        if device is None and search:
            # BlueZ forgets a device that isn't paired 30 seconds after the scan
            device = match(self.scan(FIND_TIMEOUT, until=match))
        if device is None:
            raise BluetoothError("Adapter %s not found. Is it plugged in, and the ignition on?" % address)
        return device

    def pair(self, address, pin="1234"):
        device = self._find(address, search=True)
        if device.paired:
            return

        def agent(method, body):
            # only answer for the adapter that the user chose
            if method in ("Release", "Cancel"):
                return None, ()
            if not body or body[0] != device.path:
                return None
            if method == "RequestPinCode":
                return "s", (pin,)
            if method == "RequestPasskey" and pin.isdecimal():
                return "u", (int(pin),)
            if method in ("RequestConfirmation", "RequestAuthorization"):
                return None, ()
            return None

        # BlueZ uses the agent of the program that asks to pair, so the one of the desktop stays the default
        self._call("/org/bluez", "org.bluez.AgentManager1", "RegisterAgent", "os", (OBJECT_PATH, "KeyboardDisplay"))
        try:
            self._call(device.path, DEVICE, "Pair", timeout=SLOW_CALL_TIMEOUT, handler=agent)
        finally:
            try:
                self._call("/org/bluez", "org.bluez.AgentManager1", "UnregisterAgent", "o", (OBJECT_PATH,),
                           handler=agent)
            except BluetoothError:
                pass  # don't hide the reason of a failed pairing

    def unpair(self, address):
        """ disconnects the adapter and forgets its pairing """
        device = self._find(address)
        self._call(self._adapter(), ADAPTER, "RemoveDevice", "o", (device.path,))

    def connect(self, address, channel=None):
        """ returns a socket to the serial port of a paired adapter, open as long as this BlueZ object """
        device = self._find(address)
        if not device.paired:
            raise BluetoothError("Adapter %s isn't paired" % address)
        sockets = []

        def profile(method, body):
            if method == "NewConnection":
                sockets.append(body[1].to_socket())
                return None, ()
            return None

        options = {"Role": ("s", "client"), "AutoConnect": ("b", False)}
        if channel:
            options["Channel"] = ("q", channel)
        try:
            self._call("/org/bluez", "org.bluez.ProfileManager1", "RegisterProfile", "osa{sv}",
                       (OBJECT_PATH, SPP_UUID, options))
        except BluetoothError as e:
            if e.name == "org.bluez.Error.NotPermitted":
                raise BluetoothError("Another program is using the Bluetooth serial port", e.name) from e
            raise
        try:
            self._call(device.path, DEVICE, "ConnectProfile", "s", (SPP_UUID,),
                       timeout=SLOW_CALL_TIMEOUT, handler=profile)
            if not sockets:
                raise BluetoothError("The adapter didn't open its serial port")
        except BluetoothError:
            for sock in sockets:
                sock.close()
            raise
        return sockets[0]


class BluetoothSerial(protocol_socket.Serial):
    """ the serial port of a paired adapter; the baud rate and the like are ignored """

    _bluez = None

    def open(self):
        if self._port is None:
            raise serial.SerialException("Port must be configured before it can be used.")
        if self.is_open:
            raise serial.SerialException("Port is already open.")
        self.logger = None
        self._socket = None
        address, channel = parse_url(self.portstr)
        self._bluez = BlueZ()
        try:
            self._socket = self._bluez.connect(address, channel)
            self._socket.setblocking(False)
        except Exception:
            self._bluez.close()
            self._bluez = None
            raise
        self.is_open = True

    def close(self):
        super().close()
        if self._bluez:
            self._bluez.close()
            self._bluez = None
