#!/usr/bin/env python
###########################################################################
# obd_sensors.py
#
# Copyright 2004 Donour Sizemore (donour@uchicago.edu)
# Copyright 2009 Secons Ltd. (www.obdtester.com)
# Copyright 2021 Jure Poljsak (https://github.com/barracuda-fsh/pyobd)
#
# This file is part of pyOBD.
#
# pyOBD is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# pyOBD is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with pyOBD; if not, write to the Free Software
# Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
###########################################################################
from obd.codes import DTC as pcodes  # the same table as the DTC tab

pcode_classes = {
    "P00XX": "Fuel and Air Metering and Auxiliary Emission Controls",
    "P01XX": "Fuel and Air Merering",
    "P02XX": "Fuel and Air Merering",
    "P03XX": "Ignition System or Misfire",
    "P04XX": "Auxiliary Emission Controls",
    "P05XX": "Vehicle Speed, Idle Control, and Auxiliary Inputs",
    "P06XX": "Computer and Auxiliary Outputs",
    "P07XX": "Transmission",
    "P08XX": "Transmission",
    "P09XX": "Transmission",
    "P0AXX": "Hybrid Propulsion",
    "P10XX": "Manufacturer Controlled Fuel and Air Metering and Auxiliary Emission Controls",
    "P11XX": "Manufacturer Controlled Fuel and Air Merering",
    "P12XX": "Fuel and Air Merering",
    "P13XX": "Ignition System or Misfire",
    "P14XX": "Auxiliary Emission Controls",
    "P15XX": "Vehicle Speed, Idle Control, and Auxiliary Inputs",
    "P16XX": "Computer and Auxiliary Outputs",
    "P17XX": "Transmission",
    "P18XX": "Transmission",
    "P19XX": "Transmission",
    
    }

ptest= [
      "DTCs:",
      "MIL:",
      #A
      "Misfire:",
      "Fuel system:",
      "Components:",
      #B,D
      "Catalyst:",
      "Heated Catalyst:",
      "Evaporative system:",
      "Secondary Air System:",
      "A/C Refrigerant:" ,
      "Oxygen Sensor:",
      "Oxygen Sensor Heater:",
      "EGR SystemC7:" ,
]
