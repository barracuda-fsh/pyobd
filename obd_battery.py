#!/usr/bin/env python
###########################################################################
# obd_battery.py
#
# Battery and alternator check, for the Battery tab.
#
# It follows the voltage measured by the adapter while the user starts the
# engine. These are hints, not a diagnosis: the voltage doesn't show the
# capacity of the battery, and the normal values depend on the car.
#
# This file is part of pyOBD (GPL v2 or later, see COPYING).
###########################################################################

import time

# limits for a 12 V lead-acid battery, in volts
OFF_GOOD = 12.4
OFF_LOW = 12.0
# from a load test at 21 Celsius; a good battery can be lower in the cold
START_MIN = 9.6
RUNNING_MIN = 13.5
RUNNING_MAX = 15.0

RUNNING_RPM = 400  # the engine is running above this
START_DROP = 1.0  # volts; a smaller drop is not the starter motor
START_TIME = 15  # seconds without an answer of the car before reconnecting
DROP_TIME = 5  # seconds; after this, the lower voltage is not a start any more
REST_TIME = 5  # seconds used for the voltage with the engine off
SETTLE_TIME = 10  # seconds with the engine running before giving a result
# to trust that the lowest voltage was seen
MIN_READINGS = 3
MAX_GAP = 0.5  # seconds between two readings

# rows of the table: (step, usual values)
STEPS = [
    ("Engine off", "%.1f V or more" % OFF_GOOD),
    ("Starting the engine (lowest seen)", "%.1f V or more, at 21 \u00b0C" % START_MIN),
    ("Engine running", "%.1f to %.1f V" % (RUNNING_MIN, RUNNING_MAX)),
]


class BatteryCheck:
    """ Give every reading to add(), then show rows() """

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.last = None  # time of the last reading

        self.off = None  # volts
        self.off_known = False  # don't measure it again
        self.charged = False  # the engine was running before measuring it
        self.rest = []  # last (time, volts) with the engine off

        self.level = None  # volts before the next drop
        self.dropped = None  # time when the drop started, None if there is no drop now
        self.lowest = None  # volts
        self.readings = 0  # during the drops
        self.gap = 0  # longest time between two of them, in seconds
        self.new_start = False  # the next drop is another start of the engine

        self.running = None  # volts
        self.running_since = None  # time, None if the engine is not running

    def add(self, volts, rpm):
        """ rpm is None if the car doesn't answer, which is normal while starting """
        if volts is None:
            return
        now = self.clock()
        gap = now - self.last if self.last is not None else 0
        self.last = now

        if rpm is not None and rpm >= RUNNING_RPM:
            if self.dropped is not None:
                self.end_drop(gap, volts)
            if self.running_since is None:
                self.running_since = now
                if self.off is None:
                    self.charged = True
                else:
                    self.off_known = True
            self.running = volts
        elif self.running_since is not None:
            if rpm == 0:  # without an answer, it may still be running
                self.running_since = None
                self.new_start = True
                self.level = volts
        elif self.dropped is not None or (
                self.level is not None and volts <= self.level - START_DROP):
            self.add_drop(now, gap, volts)
        elif rpm == 0 and not self.off_known:
            self.rest = [r for r in self.rest if now - r[0] <= REST_TIME]
            self.rest.append((now, volts))
            # the median: one reading at the beginning of the start changes nothing
            self.off = sorted(v for _, v in self.rest)[len(self.rest) // 2]
            self.level = self.off
        elif self.level is not None:
            self.level = max(self.level, volts)

    def add_drop(self, now, gap, volts):
        if self.dropped is None:
            self.dropped = now
            self.off_known = self.off is not None
            if self.new_start:
                self.lowest, self.readings, self.gap = None, 0, 0
                self.new_start = False
        if volts > self.level - START_DROP or now - self.dropped > DROP_TIME:
            self.end_drop(gap, volts)
            return
        self.lowest = volts if self.lowest is None else min(self.lowest, volts)
        self.readings += 1
        self.gap = max(self.gap, gap)

    def end_drop(self, gap, volts):
        self.gap = max(self.gap, gap)
        self.dropped = None
        self.level = volts

    def rows(self):
        """ (voltage, result) for each of the STEPS """
        return [
            (self.show(self.off), self.off_result()),
            (self.show(self.lowest), self.start_result()),
            (self.show(self.running), self.running_result()),
        ]

    @staticmethod
    def show(volts):
        return "----" if volts is None else "%.1f V" % volts

    def off_result(self):
        if self.off is None:
            if self.running_since is not None:
                return "Turn the engine off, and the ignition on"
            return "Waiting"
        if self.charged and self.off >= OFF_LOW:
            return "Just charged by the alternator: check again after some hours"
        if self.off >= OFF_GOOD:
            return "Good"
        if self.off >= OFF_LOW:
            return "Low: charge the battery and check again"
        return "Very low: charge the battery and check again"

    def start_result(self):
        if self.lowest is None:
            if self.running_since is not None and self.off is not None:
                return "Not measured: the adapter didn't see the drop"
            if self.off is not None and self.running_since is None:
                return "Start the engine now"
            return "Waiting"
        if self.lowest < START_MIN:
            return "Low: normal in the cold, or weak battery, starter motor or cables"
        if self.dropped is not None:
            return "Measuring..."
        if self.readings < MIN_READINGS or self.gap > MAX_GAP:
            return "Not sure: few readings, it was probably lower"
        return "Good"

    def running_result(self):
        if self.running is None:
            return "Waiting"
        if self.running_since is not None and self.clock() - self.running_since < SETTLE_TIME:
            return "Measuring..."
        if self.running < RUNNING_MIN:
            return "Low: check the alternator (it can be normal with a smart alternator)"
        if self.running > RUNNING_MAX:
            return "High: check the regulator (it can be normal for a short time)"
        return "Good"
