# ![PYOBD](/pyobd.gif) PYOBD 
This is the remake of the program pyobd, a free and open-source program for auto diagnostics. The program was originally made by Donour Sizemore a long time ago, but it wasn't operational for the last 15 years, so I upgraded it from Python 2 to Python 3 and all the new libraries to make it work again. After that, I deleted the fixed commands and used the Python-OBD library, made by Brendan Whitfield, which supports a lot more of commands and auto-detects what a cars computer supports, so it displays much more data than before. It works on all platforms - Windows, Linux and MacOS.

## Presentation on YouTube
[![Pyobd presentation video](https://img.youtube.com/vi/iKAnw_N8HbE/0.jpg)](https://www.youtube.com/watch?v=iKAnw_N8HbE)

# Table of Contents
1. [PYOBD](#pyobd)
   - [Overview](#overview)
   - [Prerequisites](#prerequisites)
   - [Installation](#installation)
      - [Windows](#windows-installation)
      - [Linux](#linux-installation)
      - [MacOS](#macos-installation)
   - [Usage](#usage)
   - [Running the Script](#running-the-script)
      - [Windows](#windows-script)
      - [Linux](#linux-script)
      - [MacOS](#macos-script)
   - [Creating the Executable](#creating-the-executable)
      - [Windows](#windows-executable)
      - [Linux](#linux-executable)
      - [MacOS](#macos-executable)

## Prerequisites:
You need an ELM327 adapter, a laptop(or a PC if your car is near), and a car that supports OBD2 standard, to use this program. In Europe all cars made since year 2001 should support OBD2 and in U.S.A. all cars made since 1996. USB, bluetooth and wifi adapters all should work. For stable and fast connection USB is preffered, after that comes bluetooth and after that WI-FI.

![ELM327](/elm327.jpg)

**All ELM327 adapters should work, but branded ones are usually better.**<br/>
This is the list of the ones are known to work:<br/>
* VGate Vlinker FS USB (This is the one I am using and it is fast and never loses connection)
* OBDPro USB Scantool<br/>
* OBDLink SX USB<br/>
* Chinese OBD2 1.5 USB<br/>
* VGate iCar Pro BLE (Bluetooth 4.0). 
* Konnwei KW903
* Chinese knockoffs ELM327 version 1.5 with PIC18F25K80 chip and FTDI chip (for USB).

## Installation
You may need to install libnsl when using Linux if it didn't come prepacked with it.

### Windows-Installation
Download the standalone executable and install the driver for your ELM327 device. 

If you have not received a driver with your adapter, then the drivers can be found [here](http://www.totalcardiagnostics.com/support/Knowledgebase/Article/View/1/0/how-to-install-elm327-usb-cable-on-windows-and-obd2-software)

### Linux-Installation
Download the standalone executable and add your user account the privileges of accesing USB and serial ports(shown below):</br>
**Note: After running these commands log out and log back in for it to take effect(or restart)**
```bash
sudo usermod -a -G dialout $USER
sudo usermod -a -G tty $USER 
```

For bluetooth adapters, you will probably need to install this:
```bash
sudo apt-get install bluetooth bluez blueman
```

`bluez-utils` was used by older Ubuntu releases. On current Ubuntu systems the
Bluetooth command-line tools, including `bluetoothctl` and `rfcomm`, are provided
by the `bluez` package.

### MacOS-Installation
Download the standalone executable and add your user account the privileges of accesing USB and serial ports: </br>
**Note: After running these commands log out and log back in for it to take effect(or restart)**
```bash
sudo usermod -a -G dialout $USER 
sudo usermod -a -G tty $USER 
```

## USAGE
For bluetooth adapters, you will need to pair the adapter once and then connect to it(for some reason on Linux I had to connect to it manually via terminal).

Run the executable or the script, connect the ELM327 to the computer and the car's OBD port, set the iginition on the car to on(you don't have to start the engine) and click CONNECT in the app. To connect, go to Configure, select the right port and the right baudrate and click connect. You can leave it at AUTO and connect, but it will take longer to connect and in some cases it will not connect. Manual is safest and fastest, but AUTO works in most cases.\

The data will display once you are connected, although most of the sensors display data only when the engine is running. If you connected and then turn the engine on, you have to wait a bit so that the program reconnects(on some cars).

The program was made with ease of use in mind. With it you can view TESTS data, SENSORS data, FREEZE FRAME data, display and clear the TROUBLE CODES and view live GRAPHS. You can also record all sensors to a file and replay them later without a car (see RECORD AND REPLAY below).

## Units:
Choose **Metric** (the default) or **Imperial** in **Configure**. It applies to the Sensors, Freeze frame and Graph tabs, live and in a replay: km/h or mph, km or miles, °C or °F, kPa or psi, Pa or inches of water, g/s or lb/min, l/h or US gal/h. Disconnect first to change it. Recordings do not depend on this setting, so the same file can be replayed in either.

## Warnings:
The Sensors tab highlights some values that suggest a problem, and says why in the **Warning** column:

| Warning | When |
|---|---|
| Too hot | Coolant above 115 °C |
| Not warming up | Coolant below 70 °C after 20 minutes. It can be normal in very cold weather, or in a diesel engine at idle |
| Adding fuel, lean? | Short + long term fuel trim above 20%, in closed loop |
| Removing fuel, rich? | Same, below -20% |
| Low, not charging? | Control module voltage below 12.2 V with the engine running |

They appear only if the problem lasts for some seconds, live and in a replay. A value just below the limit doesn't mean that everything is fine: always follow the warnings of the car. They are hints, not a diagnosis: the normal values depend on the car. The limits are at the top of `obd_checks.py`, and the warnings can be turned off in **Configure**.

## Record and replay:
**OBD-II > Record...** asks where to save the recording (a `.prec` file; the ending is added if you leave it out), connects with your Configure settings and reads every sensor the car answers, over and over, into that file (DTCs, freeze frame and VIN are read once at the start). The Sensors tab shows what is being recorded. Choose **Disconnect** to finish the file.

**OBD-II > Replay...** lets you pick a `.prec` recording and plays it back as if a car were connected: Status, Tests, Sensors, Trouble codes, Freeze frame and all Graph tabs work, but only with the sensors in the file. Frames play at the recorded speed (never faster than 10 per second). After the last frame the replay stops and disconnects; choose **Disconnect** to stop earlier. Clear DTC is disabled.

A recording cut short (crash, power loss) can still be replayed. Recordings store the raw ECU answers, so they decode exactly like live data.

**NOTE: The program only displays the engine data, not airbags, ABS and body control systems. Even if your adapter supports that, you will need a more specialized program for that.**
 
## Running the script
Install Python3 if not installed already.
You may need to install libsnl when using linux if it didn't come prepacked with it

### Windows-Script
```bash
pip install -r requirements.txt
```
The script is executed by running:
```bash
python3 pyobd.py
```

### Linux-Script
_Debian 13_
```bash
cd pyobd-main
python3 -m venv .venv
source .venv/bin/activate
pip3 install -r requirements.txt
python3 pyobd.py
```

On Debian 10 and 11 and on Ubuntu, type these commands to install the requirements(on Ubuntu replace libgstreamer-plugins-base1.0 with libgstreamer-plugins-base1.0-0): 
```bash
sudo apt-get install dpkg-dev build-essential libjpeg-dev libtiff-dev libsdl1.2-dev libgstreamer-plugins-base1.0 libnotify-dev freeglut3 freeglut3-dev libsm-dev libgtk-3-dev libwebkit2gtk-4.0-dev libxtst-dev gettext python3-dev python3-pip
sudo apt-get install python3-pip
pip3 install --upgrade pyinstaller
pip3 install --upgrade pip
sudo apt install libglib2.0-dev libsmbclient-dev libcups2-dev libgirepository1.0-dev libcurl4-openssl-dev libssl-dev libsystemd-dev librsync-dev
pip3 install -r requirements.txt
```
For Ubuntu Noble, the following should be enough to get pyobd.py to run, instead of the above
```bash
sudo apt-get install dpkg-dev build-essential libjpeg-dev libtiff-dev libsdl1.2-dev libgstreamer-plugins-base1.0-0 libnotify-dev libglut-dev libglut3.12 libsm-dev libgtk-3-dev libwebkit2gtk-4.1-dev libxtst-dev gettext python3-dev python3-pip
sudo apt install wxpython-tools numpy python3-tornado python3-pint python3-six
```
**Note: After running the commands below log out and log back in for it to take effect(or restart)**
```bash
sudo usermod -a -G dialout $USER
sudo usermod -a -G tty $USER
```

When running from a Python virtual environment:
```bash
source ~/.venv/bin/activate
python3 -m pip install -r requirements.txt
```

The script is executed by running:
```bash
python3 pyobd.py 
```

#### Bluetooth ELM327 on Ubuntu

Pair the ELM327 adapter once, then expose it as a serial device with `rfcomm`.
This procedure was verified on Ubuntu 24.04 Noble with pyobd running from a
Python virtual environment and an ELM327 Bluetooth adapter. The tested adapter
connected reliably on RFCOMM channel 2; channel 1 connected but disconnected
shortly afterwards.

Install Bluetooth tools:
```bash
sudo apt-get install bluetooth bluez blueman
```

Pair and trust the adapter. Replace `XX:XX:XX:XX:XX:XX` with the adapter MAC
address:
```bash
bluetoothctl
scan on
pair XX:XX:XX:XX:XX:XX
trust XX:XX:XX:XX:XX:XX
quit
```

You can list paired devices later with:
```bash
bluetoothctl devices
bluetoothctl info XX:XX:XX:XX:XX:XX
```

Create `/dev/rfcomm0` on RFCOMM channel 2 and leave this command running:
```bash
sudo rfcomm release rfcomm0
sudo rfcomm connect rfcomm0 XX:XX:XX:XX:XX:XX 2
```

Start pyobd in a second terminal:
```bash
source ~/.venv/bin/activate
python3 pyobd.py
```

In pyobd, open `Configure`, select `/dev/rfcomm0`, choose baud rate `38400`, and
click `Connect`.

The verified adapter responded from the same virtual environment with:
```text
ATI: ELM327 v2.1
ATRV: 12.1V
status: Car Connected
protocol: ISO 15765-4 (CAN 11/500)
```

You can inspect or remove the RFCOMM connection with:
```bash
rfcomm
sudo rfcomm release rfcomm0
```

If you prefer a binding that does not keep `rfcomm` in the foreground, use
`bind` instead of `connect`. The connection will then be opened when pyobd opens
`/dev/rfcomm0`, but the foreground `connect` command above is easier to debug:
```bash
sudo rfcomm release rfcomm0
sudo rfcomm bind rfcomm0 XX:XX:XX:XX:XX:XX 2
```

### MacOS-Script

run:
**Note: After running the commands below log out and log back in for it to take effect(or restart)**
```bash
pip install -r requirements.txt 
sudo usermod -a -G dialout $USER 
sudo usermod -a -G tty $USER
```

The script is executed by running:
```bash
python3 pyobd.py 
```

## Creating the executable
Install Python3 if not installed already.
You may need to install libsnl when using linux if it didn't come prepacked with it

### Windows-Executable
run:
```bash
pip3 install -r requirements.txt 
pip3 install pyinstaller
pip3 install --upgrade pip
pip3 install --upgrade pyinstaller
pyinstaller --onefile -c -i pyobd.ico --add-data "pyobd.ico;." pyobd.py
```

### Linux-Executable
On Debian 10 and 11 and on Ubuntu, type these commands to install the requirements(on Ubuntu replace libgstreamer-plugins-base1.0 with libgstreamer-plugins-base1.0-0): 
```bash
sudo apt-get install dpkg-dev build-essential libjpeg-dev libtiff-dev libsdl1.2-dev libgstreamer-plugins-base1.0 libnotify-dev freeglut3 freeglut3-dev libsm-dev libgtk-3-dev libwebkit2gtk-4.0-dev libxtst-dev gettext python3-dev python3-pip
sudo apt-get install python3-pip
pip3 install --upgrade pyinstaller
pip3 install --upgrade pip
sudo apt install libglib2.0-dev libsmbclient-dev libcups2-dev libgirepository1.0-dev libcurl4-openssl-dev libssl-dev libsystemd-dev librsync-dev
```

run:
```bash
pip3 install -r requirements.txt
pip3 install pyinstaller
pyinstaller --onefile -w -i pyobd.ico --add-data "pyobd.ico:." pyobd.py
```

### MacOS-Executable
run:
```bash
pip3 install -r requirements.txt
pip3 install pyinstaller
python3 -m PyInstaller --onefile -w -i pyobd.ico --add-data "pyobd.ico:." pyobd.py
```
