#!/usr/bin/env python
###########################################################################
# obd_checks.py
#
# Finds sensor values that suggest a problem, for the Sensors tab.
#
# These are hints, not a diagnosis: the normal values depend on the car. The
# limits are here to be easy to change.
#
# This file is part of pyOBD (GPL v2 or later, see COPYING).
###########################################################################

import time

import obd

RUNNING_RPM = 400  # the engine is running above this
WARM_UP_TIME = 20 * 60  # seconds
MAX_AGE = 30  # seconds; after this time without readings, start again
MIN_READINGS = 3  # wrong readings before a warning

HOT = "Too hot"
COLD = "Not warming up"
LEAN = "Adding fuel, lean?"
RICH = "Removing fuel, rich?"
LOW = "Low, not charging?"

# warning: (limit, value where the problem ends, seconds before the warning).
# The two values avoid a warning that comes and goes.
LIMITS = {
    HOT: (115, 110, 5),  # Celsius
    COLD: (70, 75, 30),  # Celsius, after WARM_UP_TIME
    LEAN: (20, 15, 15),  # percent, short + long term fuel trim
    RICH: (-20, -15, 15),  # same
    LOW: (12.2, 12.5, 30),  # volts, with the engine running
}

# the units of the limits; other sensors are not checked
SENSOR_UNITS = {
    "COOLANT_TEMP": obd.Unit.celsius,
    "RUN_TIME": obd.Unit.second,
    "RPM": obd.Unit.rpm,
    "SHORT_FUEL_TRIM_1": obd.Unit.percent,
    "LONG_FUEL_TRIM_1": obd.Unit.percent,
    "SHORT_FUEL_TRIM_2": obd.Unit.percent,
    "LONG_FUEL_TRIM_2": obd.Unit.percent,
    "CONTROL_MODULE_VOLTAGE": obd.Unit.volt,
}


class Problem:
    """ a warning that is shown when it lasts for some time """

    def __init__(self, text, now):
        self.text = text
        self.start = self.last = now
        self.readings = 1

    def is_shown(self):
        return (self.last - self.start >= LIMITS[self.text][2] and
                self.readings >= MIN_READINGS)


class SensorChecks:
    """ Give every value to add(), then ask for the warning of a sensor with text() """

    def __init__(self, clock=time.monotonic):
        self.clock = clock  # seconds; in a replay, the time of the recording
        self.values = {}  # command name -> (time, value)
        self.problems = {}  # command name -> Problem

    def add(self, command, value):
        """ value: before the conversion to imperial units """
        name = command.name
        if name == "FUEL_STATUS":
            self.values[name] = (self.clock(), value)
            return
        if name not in SENSOR_UNITS:
            return
        if value is None:  # no answer
            self.values.pop(name, None)
            self.problems.pop(name, None)
            return
        now = self.clock()
        number = value.to(SENSOR_UNITS[name]).magnitude
        self.values[name] = (now, number)

        old = self.problems.get(name)
        if old and now - old.last > MAX_AGE:
            old = None
        text = self.find_problem(name, number, old.text if old else None)
        if text is None:
            self.problems.pop(name, None)
        elif old and old.text == text:
            old.last = now
            old.readings += 1
        else:
            self.problems[name] = Problem(text, now)

    def text(self, command):
        """ the warning for this sensor, or an empty text """
        problem = self.problems.get(command.name)
        return problem.text if problem and problem.is_shown() else ""

    def last(self, name):
        """ last value of another sensor, None if it is unknown or old """
        when, value = self.values.get(name, (None, None))
        if when is None or self.clock() - when > MAX_AGE:
            return None
        return value

    def find_problem(self, name, value, old):
        """ old: the problem that this sensor already had, or None """
        def above(text):
            return value > LIMITS[text][1 if text == old else 0]

        def below(text):
            return value < LIMITS[text][1 if text == old else 0]

        if name == "COOLANT_TEMP":
            if above(HOT):
                return HOT
            if below(COLD) and (self.last("RUN_TIME") or 0) > WARM_UP_TIME:
                return COLD
            return None

        if (self.last("RPM") or 0) < RUNNING_RPM:
            return None
        if name == "CONTROL_MODULE_VOLTAGE" and below(LOW):
            return LOW
        if name in ("LONG_FUEL_TRIM_1", "LONG_FUEL_TRIM_2"):
            short = self.last(name.replace("LONG", "SHORT"))
            if short is None or not self.is_closed_loop(int(name[-1])):
                return None
            value += short
            if above(LEAN):
                return LEAN
            if below(RICH):
                return RICH
        return None

    def is_closed_loop(self, bank):
        """ the ECU only corrects the mixture with the oxygen sensors in closed loop """
        status = self.last("FUEL_STATUS")
        if not status:
            return False
        # many cars only report the first fuel system
        return (status[bank - 1] or status[0]).startswith("Closed loop")
