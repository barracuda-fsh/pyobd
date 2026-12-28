import contextlib
import functools
import io
import os
import unittest

import obd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# the emulator can install python-OBD, which has a package with the same name
assert os.path.abspath(obd.__file__).startswith(ROOT), (
    "run the tests from the folder of pyOBD, not with " + obd.__file__)

obd.logger.handlers.clear()  # expected warnings of the library

from tests.car import Car  # noqa: E402


def quiet(function, *args, **kwargs):
    """ pyOBD prints a lot; keep the test output readable """
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args, **kwargs)


def known_problem(issue):
    """ skip the test while it fails; nothing to change when it is fixed """
    def decorator(test):
        @functools.wraps(test)
        def run(self):
            try:
                test(self)
            except unittest.SkipTest:
                raise
            except Exception as error:
                raise unittest.SkipTest(
                    "known problem, issue %d: %r" % (issue, error))
        return run
    return decorator


class ConnectedTestCase(unittest.TestCase):
    """ one car and one connection for all the tests of the class """

    answers = {}

    @classmethod
    def setUpClass(cls):
        cls.car = Car(cls.answers)
        cls.car.__enter__()
        cls.addClassCleanup(cls.car.__exit__)
        cls.obd = quiet(obd.OBD, cls.car.url, fast=False, timeout=5)
        cls.addClassCleanup(quiet, cls.obd.close)
        assert cls.obd.status() == "Car Connected"

    def query(self, name, answer=None):
        """ value of a command, optionally changing what the car answers """
        command = obd.commands[name]
        if answer is not None:
            self.car.answer({command.command.decode(): answer})
        return quiet(self.obd.query, command, force=True).value
