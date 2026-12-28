"""
Simulated car for the tests, based on ELM327-emulator (a test dependency:
https://github.com/Ircama/ELM327-emulator).

pyOBD talks to it through a real TCP connection, with the same code used for a
Wi-Fi adapter. Nothing of pyOBD is mocked: a test only decides what the car
(or the adapter) answers.
"""

import logging
import re
import socket
import time

from elm import Elm
from elm.obd_message import ObdMessage


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def lines(*texts):
    """ raw lines printed by the adapter """
    return "".join("<writeln>%s</writeln>" % text for text in texts)


class Car:
    """
    Context manager running the emulator.

    `answers` is a dictionary {request: answer}. An answer can be:
    - hexadecimal data: the emulator adds the CAN header and splits it into
      several frames when needed;
    - the result of lines(): printed by the adapter as it is;
    - None: no answer at all, not even the prompt.
    Requests which are not included are answered by `scenario`, one of the
    scenarios of the emulator.
    """

    def __init__(self, answers=None, scenario="car", **options):
        if not options:
            options = {"net_port": free_port()}
        self.elm = Elm(**options)
        self.elm.ObdMessage = dict(ObdMessage)
        self.scenario = scenario
        self.answers = {}
        self.requests = []  # everything received by the adapter
        self.answer(answers or {})

    def answer(self, answers):
        """ change some answers, also while connected """
        self.answers.update(answers)
        entries = {}
        for request, response in self.answers.items():
            if response is not None and "<" not in response:
                response = "<answer>%s</answer>" % response
            entries["TEST_" + request] = {
                "Request": "^%s[0-9]?$" % re.escape(request),
                "Descr": request,
                "Priority": 1,  # before the entries of the scenario
                "Response": response,
            }
        self.elm.ObdMessage["test"] = {
            **ObdMessage[self.scenario], **entries}
        self.elm.set_sorted_obd_msg("test")

    def forget(self, *requests):
        """ go back to the answers of the scenario """
        for request in requests:
            self.answers.pop(request, None)
        self.answer({})

    def __enter__(self):
        handle = self.elm.handle_request

        def record(cmd, *args, **kwargs):
            self.requests.append(cmd)
            return handle(cmd, *args, **kwargs)

        self.elm.handle_request = record
        self.elm.__enter__()
        while self.elm.threadState == self.elm.THREAD.STARTING:
            time.sleep(0.01)
        logging.getLogger().setLevel(logging.CRITICAL + 1)
        return self

    def __exit__(self, *args):
        self.elm.terminate()

    @property
    def url(self):
        return "socket://127.0.0.1:%d" % self.elm.net_port

    def unplug(self):
        """ drop the connection, as when the adapter is unplugged """
        self.elm.terminate()
