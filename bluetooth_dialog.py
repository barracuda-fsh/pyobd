"""
Window to pair and unpair a Bluetooth ELM327 adapter on Linux,
and the way to the Bluetooth settings on Windows and macOS.
The Bluetooth part is in obd/bluetooth.py.
"""

import sys
import threading

import wx

from obd.bluetooth import BlueZ, BluetoothError, make_url, open_system_settings, parse_url

SCAN_SECONDS = 10
STATUS_COLUMN = 3


def show_tips(parent):
    """ explains what to do; returns False if the user cancelled """
    message = "1. Plug the adapter into the car and turn the ignition on.\n"
    name = "The adapter is often called OBDII, and it can be shown as another type of device, like a headset.\n\n"
    if sys.platform.startswith("linux"):
        message += ("2. Click Search, select the adapter and click Pair. The PIN is usually 1234 or 0000.\n"
                    "3. Click \"Use this adapter\", then choose Connect in the OBD-II menu.\n\n"
                    + name +
                    "If the connection fails or drops, enter 1 or 2 as the RFCOMM channel.\n\n"
                    "To unpair the adapter, select it and click Unpair.\n\nOpen the pairing window now?")
    else:
        message += ("2. Pair it in the Bluetooth settings. The PIN is usually 1234 or 0000.\n"
                    "3. Come back to pyOBD, open Configure and select the new serial port.\n\n"
                    + name)
        if sys.platform == "win32":
            message += "Windows can create two COM ports for one adapter. If the first one fails, try the other.\n\n"
        message += "To unpair the adapter, remove it in the same settings.\n\nOpen the Bluetooth settings now?"
    return wx.MessageBox(message, "Bluetooth adapter", wx.OK | wx.CANCEL | wx.ICON_INFORMATION, parent) == wx.OK


def show_system_settings(parent):
    """ for Windows and macOS, which create the serial port of a paired adapter themselves """
    try:
        open_system_settings()
    except Exception as e:
        wx.MessageBox("Can't open the Bluetooth settings, please open them yourself.\n\n%s" % e,
                      "Bluetooth adapter", wx.OK | wx.ICON_ERROR, parent)


class BluetoothDialog(wx.Dialog):
    """ after ShowModal() returned wx.ID_OK, url is the port to use """

    def __init__(self, parent, port=""):
        super().__init__(parent, title="Bluetooth adapter", style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.url = None
        self.unpaired = set()  # addresses unpaired in this window
        self.devices = []
        self.busy = False
        try:
            self.address, channel = parse_url(port)
        except BluetoothError:
            self.address, channel = None, None

        self.list = wx.ListCtrl(self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL, size=(690, 220))
        for column, (title, width) in enumerate((("Name", 230), ("Address", 170), ("Type", 120), ("Status", 150))):
            self.list.InsertColumn(column, title, width=width)

        self.pin = wx.TextCtrl(self, value="1234")
        self.channel = wx.TextCtrl(self, value=str(channel or ""))
        self.channel.SetHint("automatic")
        self.channel.SetToolTip("Leave empty, unless the connection fails or drops. Then try 1 or 2.")
        fields = wx.FlexGridSizer(cols=2, vgap=5, hgap=10)
        fields.Add(wx.StaticText(self, label="PIN, usually 1234 or 0000:"), 0, wx.ALIGN_CENTER_VERTICAL)
        fields.Add(self.pin)
        fields.Add(wx.StaticText(self, label="RFCOMM channel (1-30):"), 0, wx.ALIGN_CENTER_VERTICAL)
        fields.Add(self.channel)

        self.search_button = wx.Button(self, label="Search")
        self.pair_button = wx.Button(self, label="Pair")
        self.unpair_button = wx.Button(self, label="Unpair")
        self.use_button = wx.Button(self, label="Use this adapter")
        self.close_button = wx.Button(self, wx.ID_CANCEL, "Close")
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        for button in (self.search_button, self.pair_button, self.unpair_button, self.use_button):
            buttons.Add(button, 0, wx.RIGHT, 5)
        buttons.AddStretchSpacer()
        buttons.Add(self.close_button)

        self.status = wx.StaticText(self, label="", style=wx.ST_NO_AUTORESIZE)

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.list, 1, wx.EXPAND | wx.ALL, 10)
        sizer.Add(fields, 0, wx.LEFT | wx.RIGHT, 10)
        sizer.Add(self.status, 0, wx.EXPAND | wx.ALL, 10)
        sizer.Add(buttons, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.SetSizerAndFit(sizer)
        self.CentreOnParent()

        self.list.Bind(wx.EVT_LIST_ITEM_SELECTED, self.on_select)
        self.list.Bind(wx.EVT_LIST_ITEM_DESELECTED, self.on_select)
        self.search_button.Bind(wx.EVT_BUTTON, self.on_search)
        self.pair_button.Bind(wx.EVT_BUTTON, self.on_pair)
        self.unpair_button.Bind(wx.EVT_BUTTON, self.on_unpair)
        self.use_button.Bind(wx.EVT_BUTTON, self.on_use)
        self.close_button.Bind(wx.EVT_BUTTON, self.on_close)
        self.Bind(wx.EVT_CLOSE, self.on_close)

        self.run("Reading the paired adapters...", lambda bluez: None,
                 'Plug the adapter into the car, turn the ignition on and click "Search".')

    # ---- work in a thread, so the window doesn't freeze ----

    def run(self, message, work, done):
        """ work(bluez) runs in a thread; the list is refreshed after it """
        self.busy = True
        self.status.SetLabel(message)
        self.update_buttons()

        def thread():
            devices = None
            result = done
            try:
                with BlueZ() as bluez:
                    try:
                        work(bluez)
                    finally:
                        devices = bluez.devices()
            except Exception as e:
                result = str(e)
            wx.CallAfter(self.finished, devices, result)

        threading.Thread(target=thread, daemon=True).start()

    def finished(self, devices, message):
        self.busy = False
        self.show_devices(self.devices if devices is None else devices)
        self.status.SetLabel(message)
        self.update_buttons()

    # ---- list ----

    def show_devices(self, devices):
        self.devices = devices
        address = self.address  # deleting the rows deselects it
        self.list.DeleteAllItems()
        for row, device in enumerate(self.devices):
            self.list.InsertItem(row, device.name)
            self.list.SetItem(row, 1, device.address)
            self.list.SetItem(row, 2, device.kind)
            self.list.SetItem(row, STATUS_COLUMN, ("Paired" if device.paired else "Not paired")
                              + (", connected" if device.connected else ""))
            if not device.may_be_adapter:
                self.list.SetItemTextColour(row, wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT))
            if device.address == address:
                self.list.Select(row)
        self.address = address
        self.update_buttons()

    def selected(self):
        row = self.list.GetFirstSelected()
        return self.devices[row] if 0 <= row < len(self.devices) else None

    def on_select(self, event):
        device = self.selected()
        if device:
            self.address = device.address
            if not self.busy:
                self.status.SetLabel(self.describe(device))
        self.update_buttons()

    @staticmethod
    def describe(device):
        if device.may_be_adapter:
            return ""
        if device.paired:
            return "%s has no serial port, so it isn't an adapter. pyOBD leaves it alone." % device.name
        return "%s doesn't look like an adapter (type: %s). You can still try to pair it." % (device.name, device.kind)

    def update_buttons(self):
        device = self.selected()
        ready = not self.busy
        # don't let the user lose the keyboard by mistake
        paired_adapter = device is not None and device.paired and device.may_be_adapter
        self.search_button.Enable(ready)
        self.close_button.Enable(ready)
        self.pair_button.Enable(ready and device is not None and not device.paired)
        self.unpair_button.Enable(ready and paired_adapter)
        self.use_button.Enable(ready and paired_adapter)

    # ---- buttons ----

    def on_search(self, event):
        self.run("Searching for %d seconds..." % SCAN_SECONDS,
                 lambda bluez: bluez.scan(SCAN_SECONDS, lambda devices: wx.CallAfter(self.show_devices, devices)),
                 'Select your adapter and click "Pair". It is often called OBDII.')

    def on_pair(self, event):
        device, pin = self.selected(), self.pin.GetValue().strip()
        self.list.SetItem(self.list.GetFirstSelected(), STATUS_COLUMN, "Pairing...")
        self.run("Pairing with %s..." % device.name, lambda bluez: bluez.pair(device.address, pin),
                 'Paired with %s. Click "Use this adapter".' % device.name)

    def on_unpair(self, event):
        device = self.selected()
        if wx.MessageBox("Disconnect and unpair %s (%s, type: %s)?" % (device.name, device.address, device.kind), "Unpair",
                         wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
            return

        self.list.SetItem(self.list.GetFirstSelected(), STATUS_COLUMN, "Unpairing...")

        def work(bluez):
            bluez.unpair(device.address)
            self.unpaired.add(device.address)

        self.run("Unpairing %s..." % device.name, work, "%s is unpaired." % device.name)

    def on_use(self, event):
        channel = self.channel.GetValue().strip()
        url = make_url(self.selected().address) + ("?channel=" + channel if channel else "")
        try:
            parse_url(url)
        except BluetoothError as e:
            self.status.SetLabel(str(e))
            return
        self.url = url
        self.EndModal(wx.ID_OK)

    def on_close(self, event):
        if not self.busy:
            self.EndModal(wx.ID_CANCEL)
