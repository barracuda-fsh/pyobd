""" Connecting to the adapter and to the car, and losing the connection. """

import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import SkipTest

import obd
from obd import utils
from obd.OBDCommand import OBDCommand
from obd.decoders import raw_string
from obd.protocols import ECU, UnknownProtocol
from obd.utils import OBDStatus

from tests.base import ConnectedTestCase, quiet
from tests.car import Car, free_port, lines


class ConnectionTestCase(unittest.TestCase):
    def connect(self, answers=None, url=None, car=None, **options):
        """ new car and new connection """
        if url is None:
            self.car = car or Car(answers)
            self.car.__enter__()
            self.addCleanup(self.car.__exit__)
            url = self.car.url
        options = {"fast": False, "timeout": 5, "baudrate": 38400, **options}
        connection = quiet(obd.OBD, url, **options)
        self.addCleanup(quiet, connection.close)
        return connection


class SuccessfulConnectionTests(ConnectionTestCase):
    def test_automatic(self):
        connection = self.connect(baudrate=None)
        self.assertEqual(connection.status(), OBDStatus.CAR_CONNECTED)
        self.assertTrue(connection.is_connected())
        self.assertEqual(connection.port_name(), self.car.url)
        self.assertEqual(connection.interface.baudrate(), 38400)
        self.assertEqual(self.car.requests[-1][:2], "09")
        self.assertTrue(connection.supports(obd.commands.RPM))
        self.assertTrue(connection.supports(obd.commands.DTC_RPM))
        self.assertFalse(connection.supports(obd.commands.FUEL_PRESSURE))
        quiet(connection.print_commands)
        quiet(connection.close)
        self.assertEqual(connection.status(), OBDStatus.NOT_CONNECTED)

    def test_manual_protocol(self):
        connection = self.connect(protocol="6", check_voltage=False)
        self.assertEqual(connection.status(), OBDStatus.CAR_CONNECTED)
        self.assertIn("ATTP6", self.car.requests)

    def test_wake_up(self):
        connection = self.connect(start_low_power=True)
        self.assertEqual(connection.status(), OBDStatus.CAR_CONNECTED)

    def test_protocols_one_by_one(self):
        # ATDPN returns 0; the car only answers with the second protocol
        car = Car({"ATDPN": lines("0"), "0100": lines("NO DATA")})
        handle = car.elm.handle_request

        def found(cmd, *args, **kwargs):
            if cmd == "ATTP8":
                car.forget("0100")
            return handle(cmd, *args, **kwargs)

        car.elm.handle_request = found
        connection = self.connect(car=car)
        self.assertEqual(connection.protocol_id(), "8")
        self.assertNotIn("ATTP1", car.requests)

    def test_no_supported_pids(self):
        connection = self.connect({"0120": lines("NO DATA")})
        self.assertTrue(connection.supports(obd.commands.RPM))
        self.assertFalse(connection.supports(obd.commands.DISTANCE_W_MIL))


class FailedConnectionTests(ConnectionTestCase):
    def check(self, answers, **options):
        connection = self.connect(answers, **options)
        self.assertEqual(connection.status(), OBDStatus.NOT_CONNECTED)
        self.assertEqual(connection.supported_commands, set())

    def test_no_adapter(self):
        self.check(None, url="socket://127.0.0.1:%d" % free_port())
        self.check(None, url="not_a_port_%d" % free_port())

    def test_not_an_elm(self):
        self.check({"ATZ": lines("HELLO")})

    def test_rejected_commands(self):
        for request in ("ATE0", "ATH1", "ATL0"):
            with self.subTest(request):
                self.check({request: lines("?")})
                sent = [r for r in self.car.requests if r != "ATZ"]
                self.assertEqual(sent[-1], request)  # and then closed

    def test_voltage(self):
        for answer in (lines("1.2V"), lines("ERROR"), lines("12V", "12V")):
            with self.subTest(answer):
                self.check({"ATRV": answer})
                self.assertNotIn("0100", self.car.requests)

    def test_ignition_off(self):
        unable = lines("UNABLE TO CONNECT")
        self.check({"0100": unable, "ATDPN": lines("A0")})
        self.assertIn("ATTPA", self.car.requests)  # all the protocols
        self.check({"0100": unable}, protocol="6", check_voltage=False)

    def test_no_protocol_number(self):
        self.check({"0100": lines("NO DATA"), "ATDPN": ""})

    def test_invalid_protocol(self):
        self.check(None, protocol="Z")

    def test_wrong_baudrate(self):
        # without the echo, no baud rate is recognized
        car = Car(net_port=free_port(), no_echo=True)
        self.check(None, car=car, baudrate=None)
        self.assertNotIn("ATE0", self.car.requests)


class LostConnectionTests(ConnectionTestCase):
    def test_unplugged(self):
        connection = self.connect()
        interface = connection.interface
        self.car.unplug()
        time.sleep(0.2)
        self.assertTrue(quiet(
            connection.query, obd.commands.RPM).is_null())
        self.assertEqual(connection.status(), OBDStatus.NOT_CONNECTED)
        self.assertTrue(quiet(
            connection.query, obd.commands.RPM).is_null())
        self.assertIsNone(quiet(interface.send_and_parse, b"010C"))
        self.assertEqual(interface.port_name(), "")
        self.assertIsNone(connection.low_power())
        self.assertIsNone(connection.normal_power())

    def test_unplugged_while_reading(self):
        connection = self.connect()
        self.car.elm.delay = 1  # seconds before each answer
        timer = threading.Timer(0.4, lambda: self.car.elm.sock_conn.close())
        timer.start()
        self.assertTrue(quiet(
            connection.query, obd.commands.RPM).is_null())
        self.assertEqual(connection.status(), OBDStatus.NOT_CONNECTED)

    def test_no_answer(self):
        connection = self.connect()
        self.car.elm.delay = 11  # more than the timeout of 10 seconds
        self.assertTrue(quiet(
            connection.query, obd.commands.RPM).is_null())
        self.assertEqual(connection.status(), OBDStatus.NOT_CONNECTED)

    def test_ecu_not_selected(self):
        # the adapter doesn't accept the header: don't ask the previous ECU
        connection = self.connect({"ATSH7E5": lines("?")})
        self.car.requests.clear()
        command = OBDCommand("X", "x", b"010D", 0, raw_string, header=b"7E5")
        self.assertTrue(quiet(
            connection.query, command, force=True).is_null())
        self.assertEqual(self.car.requests, ["AT SH 7E5 "])
        self.assertEqual(connection.status(), OBDStatus.CAR_CONNECTED)
        self.assertEqual(quiet(connection.query, obd.commands.RPM).value.units,
                         obd.Unit.rpm)

    def test_ecu_not_selected_in_fast_mode(self):
        # an empty command repeats the last one, which was not the query
        connection = self.connect({"ATSH7E5": lines("?")}, fast=True)
        rpm = obd.commands.RPM
        command = OBDCommand("X", "x", b"010D", 0, raw_string, header=b"7E5")
        for query in (rpm, rpm, command):
            quiet(connection.query, query, force=True)
        self.assertFalse(quiet(connection.query, rpm).is_null())

    def test_lost_while_selecting_the_ecu(self):
        # the adapter only answers with the prompt: pyOBD closes the port
        connection = self.connect({"ATSH7E5": lines("")})
        command = OBDCommand("X", "x", b"010D", 0, raw_string, header=b"7E5")
        self.assertTrue(quiet(
            connection.query, command, force=True).is_null())
        self.assertEqual(connection.status(), OBDStatus.NOT_CONNECTED)

    def test_closed(self):
        connection = self.connect()
        quiet(connection.close)
        self.assertEqual(connection.protocol_name(), "")
        self.assertEqual(connection.protocol_id(), "")
        self.assertEqual(connection.port_name(), "")
        self.assertEqual(connection.low_power(), OBDStatus.NOT_CONNECTED)
        self.assertEqual(connection.normal_power(), OBDStatus.NOT_CONNECTED)
        self.assertTrue(connection.query(obd.commands.RPM).is_null())


class QueryTests(ConnectedTestCase):
    def test_unsupported(self):
        command = obd.commands.FUEL_PRESSURE
        self.assertTrue(quiet(self.obd.query, command).is_null())
        self.assertNotIn("010A", self.car.requests)

    def test_no_data(self):
        self.car.answer({"010D": lines("NO DATA")})
        self.assertIsNone(self.query("SPEED"))

    def test_other_ecu(self):
        # ask the hybrid ECU, and then the engine again
        hybrid = OBDCommand("SOC", "State of charge", b"015B", 0, raw_string,
                            header=b"7E2")
        self.assertRegex(
            quiet(self.obd.query, hybrid, force=True).value, "^7EA")
        self.assertIn("AT SH 7E2 ", self.car.requests)
        self.assertRegex(self.query("ELM_VERSION"), "ELM327")
        self.assertIn("AT SH 7E0 ", self.car.requests)

    def test_unknown_protocol(self):
        # before the detection of the protocol, everything is accepted
        interface = self.obd.interface
        protocol = interface._ELM327__protocol
        interface._ELM327__protocol = UnknownProtocol([])
        try:
            message, = quiet(interface.send_and_parse, b"0101")
        finally:
            interface._ELM327__protocol = protocol
        self.assertEqual(message.ecu, ECU.UNKNOWN)

    def test_rejected_header(self):
        command = OBDCommand("X", "x", b"010D", 0, raw_string, header=b"XYZ")
        quiet(self.obd.query, command, force=True)
        quiet(self.obd.query, obd.commands.SPEED, force=True)
        self.assertNotIn("AT SH 7E0 ", self.car.requests[-2:])

    def test_low_power(self):
        self.assertIn("OK", quiet(self.obd.low_power))
        self.assertEqual(self.query("ELM_VERSION"), "ELM327 v1.5")
        self.car.answer({"ATLP": lines("NOT OKAY")})
        self.assertNotIn("OK", quiet(self.obd.low_power))
        self.car.forget("ATLP")


class FastModeTests(ConnectionTestCase):
    def test_fast(self):
        connection = self.connect(fast=True)
        self.car.requests.clear()
        for _ in range(3):
            response = quiet(connection.query, obd.commands.COOLANT_TEMP)
            self.assertFalse(response.is_null())
        # the number of expected frames, and then only a carriage return,
        # which the emulator replaces with the last command
        self.assertEqual(self.car.requests, ["0105", "01051", "01051"])


class CommandTests(ConnectedTestCase):
    def test_table(self):
        commands = obd.commands
        self.assertIs(commands[1][0x0C], commands.RPM)
        self.assertIs(commands["RPM"], commands.RPM)
        self.assertIsNone(commands[1.5])
        self.assertIn("RPM", commands)
        self.assertNotIn("modes", commands)
        self.assertTrue(commands.has_command(commands.RPM))
        self.assertTrue(commands.has_pid(1, 0x0C))
        for mode, pid in ((-1, 0), (1, -1), (99, 0), (1, 999), (1, 0x70)):
            self.assertFalse(commands.has_pid(mode, pid))
        self.assertGreater(len(commands), 200)

    def test_command(self):
        rpm = obd.commands.RPM
        self.assertEqual((rpm.mode, rpm.pid), (1, 0x0C))
        self.assertEqual(str(rpm), "b'010C': Engine RPM")
        self.assertEqual(rpm, rpm.clone())
        self.assertNotEqual(rpm, "010C")
        version = obd.commands.ELM_VERSION
        self.assertEqual((version.mode, version.pid), (None, None))
        self.assertIsNone(obd.commands.GET_DTC.pid)

        self.assertIn("ecu=ECU.ENGINE", repr(rpm))
        self.assertIn("ecu=ECU.ALL", repr(obd.commands.GET_DTC))
        other = OBDCommand("X", "Other", b"01", 0, raw_string,
                           ECU.TRANSMISSION, header=b"7E1")
        self.assertIn("ecu=ECU.TRANSMISSION", repr(other))
        self.assertIn("header=b'7E1'", repr(other))
        self.assertEqual(str(other), "b'7E101': Other")


class AsyncTests(ConnectionTestCase):
    def connect_async(self, answers=None):
        self.car = Car(answers)
        self.car.__enter__()
        self.addCleanup(self.car.__exit__)
        connection = quiet(obd.Async, self.car.url, baudrate=38400, timeout=5,
                           fast=False, delay_cmds=0.01)
        self.addCleanup(quiet, connection.close)
        return connection

    def wait(self, condition):
        limit = time.time() + 5
        while not condition() and time.time() < limit:
            time.sleep(0.01)
        self.assertTrue(condition())

    def test_updates(self):
        connection = self.connect_async({"010D": "41 0D 30"})
        speed, values, others = obd.commands.SPEED, [], []
        quiet(connection.start)  # nothing to watch
        self.assertFalse(connection.running)
        connection.watch(obd.commands.FUEL_PRESSURE)  # not supported
        connection.watch(speed, callback=values.append)
        connection.watch(speed, callback=others.append)
        self.assertTrue(connection.query(speed).is_null())

        connection.start()
        connection.start()  # no effect
        self.wait(lambda: len(values) > 2 and others)
        self.assertEqual(connection.query(speed).value.magnitude, 48)
        self.assertTrue(connection.query(obd.commands.RPM).is_null())

        # the list can't be changed while running
        connection.watch(obd.commands.RPM)
        connection.unwatch(speed)
        connection.unwatch_all()
        with connection.paused() as was_running:
            self.assertTrue(was_running)
            self.assertFalse(connection.running)
            connection.unwatch(speed, callback=others.append)
        self.assertTrue(connection.running)
        connection.stop()

    def test_unwatch(self):
        connection = self.connect_async()
        speed, rpm = obd.commands.SPEED, obd.commands.RPM
        callback = [].append
        connection.watch(speed, callback)
        connection.unwatch(speed, callback)  # the last one
        connection.watch(rpm)
        connection.unwatch(rpm)
        connection.unwatch(rpm)  # no effect
        connection.start()
        self.assertFalse(connection.running)

        # everything unwatched while the loop is active
        connection.watch(rpm)
        connection._Async__delay_cmds = 0.5
        connection.start()
        self.wait(lambda: not connection.query(rpm).is_null())
        time.sleep(0.1)
        connection._Async__commands = {}
        time.sleep(0.9)
        self.assertTrue(connection.running)
        connection.stop()
        connection.unwatch_all()

    def test_unplugged(self):
        connection = self.connect_async()
        connection.watch(obd.commands.RPM)
        connection.start()
        time.sleep(0.2)
        self.car.unplug()
        self.wait(lambda: not connection.running)
        connection.start()
        self.assertFalse(connection.running)


class UtilsTests(unittest.TestCase):
    def test_contiguous(self):
        for numbers, expected in (([1, 2, 3], True), ([], False),
                                  ([2, 3], False), ([1, 2], False),
                                  ([1, 1, 3], False)):
            self.assertIs(utils.contiguous(numbers, 1, 3), expected)


@unittest.skipUnless(sys.platform.startswith("linux"), "needs a Linux pty")
class PseudoTerminalTests(unittest.TestCase):
    """ the emulator as a serial port """

    def setUp(self):
        self.car = Car(net_port=None)
        self.car.__enter__()
        self.addCleanup(self.car.__exit__)
        self.pty = self.car.elm.get_pty()

    def test_pty(self):
        connection = quiet(obd.OBD, self.pty, timeout=5, fast=False)
        self.assertEqual(connection.status(), OBDStatus.CAR_CONNECTED)
        self.assertEqual(connection.port_name(), self.pty)
        quiet(connection.close)

    def test_scan(self):
        # only root can add a device name, e.g. in the container of the CI
        name = "/dev/ttyUSB97"
        try:
            os.symlink(self.pty, name)
        except OSError as error:
            raise SkipTest(str(error))
        self.addCleanup(os.unlink, name)
        self.assertIn(name, quiet(utils.scan_serial))
        self.car.answer({"ATZ": lines("HELLO")})  # not an adapter
        connection = quiet(obd.OBD, timeout=5, fast=False)
        self.assertEqual(connection.status(), OBDStatus.NOT_CONNECTED)
        self.car.forget("ATZ")
        time.sleep(1.5)  # the adapter was reset by the previous connection
        connection = quiet(obd.OBD, timeout=5, fast=False)
        self.assertEqual(connection.port_name(), name)
        self.assertEqual(connection.status(), OBDStatus.CAR_CONNECTED)
        quiet(connection.close)

    def test_no_ports(self):
        if quiet(utils.scan_serial):
            raise SkipTest("this computer has serial ports")
        connection = quiet(obd.OBD)
        self.assertEqual(connection.status(), OBDStatus.NOT_CONNECTED)

    def test_unplugged_while_detecting_the_baudrate(self):
        connection = quiet(obd.OBD, self.pty, timeout=5, fast=False)
        interface = connection.interface
        self.assertTrue(quiet(interface.set_baudrate, 9600))
        self.car.unplug()
        time.sleep(0.5)
        self.assertFalse(quiet(interface.auto_baudrate))
        quiet(connection.close)


class PortTests(unittest.TestCase):
    def test_missing_port(self):
        self.assertFalse(utils.try_port(
            os.path.join(tempfile.gettempdir(), "no_port")))


if __name__ == "__main__":
    unittest.main()
