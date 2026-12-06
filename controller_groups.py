"""Controller response sets with mutually exclusive membership checklists."""
import tkinter as tk
from tkinter import ttk
from track_controls import DeviceChecklist, ColorRange, PANEL, TEXT, MUTED, ACCENT
from controller_support import CONTROLLER_IDS


class ControllerSet(tk.Frame):
    def __init__(self, parent, owner, config):
        super().__init__(parent, bg=PANEL, padx=8, pady=10, highlightthickness=1, highlightbackground='#2a2a3a')
        self.owner = owner
        self.name = tk.StringVar(value=config['name'])
        self.rumble = tk.BooleanVar(value=config['rumble_enabled'])
        self.gain = tk.DoubleVar(value=config['gain'])
        self.threshold = tk.DoubleVar(value=config['threshold'])
        top = tk.Frame(self, bg=PANEL); top.pack(fill='x')
        tk.Entry(top, textvariable=self.name, width=14, bg='#0f0f14', fg=TEXT, insertbackground=TEXT, font=('Courier New', 10), relief='flat').pack(side='left', ipady=4)
        tk.Checkbutton(top, text='Rumble', variable=self.rumble, bg=PANEL, fg=TEXT, selectcolor='#2a2a3a', activebackground=PANEL, activeforeground=TEXT).pack(side='left', padx=8)
        tk.Button(top, text='Remove', command=lambda: owner.remove(self), bg='#2a2a3a', fg=TEXT, relief='flat').pack(side='right')
        row = tk.Frame(self, bg=PANEL); row.pack(fill='x', pady=8)
        tk.Label(row, text='XINPUT CONTROLLER', bg=PANEL, fg=MUTED, font=('Courier New', 9)).pack(side='left', padx=(0, 8))
        self.members = DeviceChecklist(row, lambda: owner.claim(self), all_label='All controllers', show_offline=True)
        self.members.configure(width=22)
        self.members.pack(side='left')
        self.members.set_selected(config['members'], notify=False)
        controls = tk.Frame(self, bg=PANEL); controls.pack(fill='x')
        for label, variable in [('Strength', self.gain), ('Threshold', self.threshold)]:
            tk.Label(controls, text=label, bg=PANEL, fg=MUTED, font=('Courier New', 9)).pack(side='left')
            tk.Scale(controls, variable=variable, from_=0, to=1, resolution=0.05, orient='horizontal', length=120, bg=PANEL, fg=TEXT, troughcolor='#2a2a3a', highlightthickness=0, font=('Courier New', 9)).pack(side='left', padx=(2, 10))
        tk.Label(self, text='LED color input range', bg=PANEL, fg=MUTED, font=('Courier New', 9)).pack(anchor='w', pady=(6, 2))
        self.color_range = ColorRange(self, config['color_min'], config['color_max'], owner.changed)
        self.color_range.pack(fill='x')
        for variable in (self.name, self.rumble, self.gain, self.threshold):
            variable.trace_add('write', lambda *_args: owner.changed())

    def snapshot(self):
        minimum, maximum = self.color_range.get()
        return {'name': self.name.get(), 'members': self.members.selected(), 'rumble_enabled': self.rumble.get(),
            'gain': self.gain.get(), 'threshold': self.threshold.get(), 'color_min': minimum, 'color_max': maximum}


class ControllerGroups(tk.Frame):
    def __init__(self, parent, groups, on_change):
        super().__init__(parent, bg=PANEL)
        self.on_change, self.rows, self.devices = on_change, [], []
        self.canvas = tk.Canvas(self, width=500, height=230, bg=PANEL, highlightthickness=0)
        scroll = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y'); self.canvas.pack(fill='both', expand=True)
        self.inner = tk.Frame(self.canvas, bg=PANEL)
        self.window = self.canvas.create_window(0, 0, anchor='nw', window=self.inner)
        self.inner.bind('<Configure>', lambda _event: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>', lambda event: self.canvas.itemconfigure(self.window, width=event.width))
        for group in groups:
            self.add(group, notify=False)

    def add(self, config, notify=True):
        if len(self.rows) >= 4:
            return
        row = ControllerSet(self.inner, self, config)
        row.pack(fill='x', pady=(0, 8))
        self.rows.append(row)
        row.members.set_devices(self.devices)
        self.bind_wheel(row)
        if notify:
            self.changed()

    def bind_wheel(self, widget):
        def wheel(event):
            self.canvas.yview_scroll(-int(event.delta / 120), 'units')
            return 'break'
        widget.bind('<MouseWheel>', wheel)
        for child in widget.winfo_children():
            self.bind_wheel(child)

    def remove(self, row):
        self.rows.remove(row); row.destroy(); self.changed()

    def claim(self, row):
        members = row.members.selected()
        claimed = set(CONTROLLER_IDS if '*' in members else members)
        for other in self.rows:
            if other is row:
                continue
            previous = other.members.selected()
            expanded = set(CONTROLLER_IDS if '*' in previous else previous)
            if expanded & claimed:
                other.members.set_selected(sorted(expanded - claimed), notify=False)
        self.changed()

    def set_devices(self, known):
        mapping = {device['id']: device for device in known if device.get('kind') == 'controller'}
        self.devices = [mapping.get(key, {'id': key, 'tag': f'XInput {index + 1}', 'index': index, 'kind': 'controller', 'connected': False}) for index, key in enumerate(CONTROLLER_IDS)]
        for row in self.rows:
            row.members.set_devices(self.devices)

    def snapshot(self):
        return [row.snapshot() for row in self.rows]

    def changed(self):
        if self.on_change:
            self.on_change()
