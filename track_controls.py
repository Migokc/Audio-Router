"""Per-track effect routing and a non-crossing dual-handle input range."""
import tkinter as tk

PURPOSES = ('color', 'vibration', 'rumble')
BG, PANEL, TEXT, MUTED, ACCENT = '#0f0f14', '#1a1a24', '#e8e8f0', '#888899', '#6c63ff'


class PurposeChecklist(tk.Menubutton):
    def __init__(self, parent, on_change=None):
        self.summary = tk.StringVar(master=parent)
        super().__init__(parent, textvariable=self.summary, bg='#2a2a3a', fg=TEXT,
                         activebackground=ACCENT, activeforeground=TEXT, relief='flat',
                         indicatoron=True, width=28, anchor='w', font=('Courier New', 9), padx=5, pady=3)
        self.on_change = on_change
        self.variables = {name: tk.BooleanVar(master=self, value=True) for name in PURPOSES}
        self.menu = tk.Menu(self, tearoff=False, bg=PANEL, fg=TEXT, activebackground=ACCENT, activeforeground=TEXT, selectcolor='#4ade80')
        self.configure(menu=self.menu)
        for key, label in [('color', 'Color · website + LEDs'), ('vibration', 'Vibration · phones'), ('rumble', 'Rumble · controller')]:
            self.menu.add_checkbutton(label=label, variable=self.variables[key], command=self.changed)
        self.changed(notify=False)

    def selected(self):
        return tuple(key for key in PURPOSES if self.variables[key].get())

    def set_selected(self, purposes, notify=True):
        if not isinstance(purposes, (list, tuple, set)) or any(key not in PURPOSES for key in purposes):
            raise ValueError('Unknown track purpose.')
        for key, variable in self.variables.items():
            variable.set(key in purposes)
        self.changed(notify)

    def changed(self, notify=True):
        self.summary.set(' + '.join(name.title() for name in self.selected()) or 'Audio only')
        if notify and self.on_change:
            self.on_change()


class DeviceChecklist(tk.Menubutton):
    def __init__(self, parent, on_change=None, all_label='All devices (including new devices)', show_offline=False):
        self.summary = tk.StringVar(master=parent, value='All devices')
        super().__init__(parent, textvariable=self.summary, bg='#2a2a3a', fg=TEXT,
            activebackground=ACCENT, activeforeground=TEXT, relief='flat', indicatoron=True,
            width=28, anchor='w', font=('Courier New', 9), padx=5, pady=3)
        self.on_change = on_change
        self.all_label, self.show_offline = all_label, show_offline
        self.all = tk.BooleanVar(master=self, value=True)
        self.chosen, self.known, self.variables = set(), {}, {}
        self.menu = tk.Menu(self, tearoff=False, bg=PANEL, fg=TEXT, activebackground=ACCENT, activeforeground=TEXT, selectcolor='#4ade80')
        self.configure(menu=self.menu)
        self.set_devices([])

    def selected(self):
        return ['*'] if self.all.get() else sorted(self.chosen)

    def set_selected(self, targets, notify=True):
        if not isinstance(targets, list) or any(not isinstance(value, str) for value in targets):
            raise ValueError('Invalid destination selection.')
        self.all.set('*' in targets)
        self.chosen = set(targets) - {'*'}
        self.set_devices(list(self.known.values()))
        if notify and self.on_change:
            self.on_change()

    def set_devices(self, devices):
        self.known.update({device['id']: device for device in devices})
        self.menu.delete(0, 'end')
        self.menu.add_checkbutton(label=self.all_label, variable=self.all, command=self.toggle_all)
        self.menu.add_separator()
        self.variables = {}
        shown = [d for d in devices if self.show_offline or d.get('connected') or d['id'] in self.chosen]
        for device_id in self.chosen:
            if not any(d['id'] == device_id for d in shown):
                shown.append(self.known.get(device_id, {'id': device_id, 'tag': device_id, 'connected': False}))
        for device in shown:
            key = device['id']
            variable = tk.BooleanVar(master=self, value=self.all.get() or key in self.chosen)
            self.variables[key] = variable
            label = device['tag']
            if device.get('kind') == 'controller' and not label.startswith('XInput '):
                label += f' · XInput {device["index"] + 1}' if 'index' in device else ' · controller'
            elif device.get('kind') == 'strip':
                label += ' · LED strip'
            if not device.get('connected'):
                label += ' (offline)'
            self.menu.add_checkbutton(label=label, variable=variable, command=lambda key=key: self.toggle_device(key))
        if not shown:
            self.menu.add_command(label='No devices connected yet', state='disabled')
        self.update_summary()

    def toggle_all(self):
        self.chosen.clear()
        for variable in self.variables.values():
            variable.set(self.all.get())
        self.notify()

    def toggle_device(self, key):
        if self.all.get():
            self.all.set(False)
            self.chosen = {device_id for device_id, variable in self.variables.items() if variable.get()}
        elif self.variables[key].get():
            self.chosen.add(key)
        else:
            self.chosen.discard(key)
        self.notify()

    def update_summary(self):
        self.summary.set(self.all_label.split(' (')[0] if self.all.get() else ', '.join(self.known.get(key, {'tag': key})['tag'] for key in sorted(self.chosen)) or 'None selected')

    def notify(self):
        self.update_summary()
        if self.on_change:
            self.on_change()


class ColorRange(tk.Frame):
    """A 1%-minimum gap keeps the Min and Max handles from crossing."""
    def __init__(self, parent, minimum=0.0, maximum=1.0, on_change=None):
        super().__init__(parent, bg=PANEL)
        if not 0 <= minimum < maximum <= 1 or maximum - minimum < 0.01 - 1e-9:
            raise ValueError('Color range needs at least a 1% gap.')
        self.minimum, self.maximum = minimum, maximum
        self.on_change, self.handle = on_change, 'min'
        self.value_label = tk.StringVar()
        tk.Label(self, textvariable=self.value_label, bg=PANEL, fg=TEXT, font=('Courier New', 11, 'bold')).pack(fill='x')
        self.canvas = tk.Canvas(self, width=420, height=66, bg=PANEL, highlightthickness=0, takefocus=True)
        self.canvas.pack(fill='x')
        self.canvas.bind('<Configure>', lambda _event: self.draw())
        self.canvas.bind('<Button-1>', self.press)
        self.canvas.bind('<B1-Motion>', self.drag)
        self.canvas.bind('<Left>', lambda _event: self.nudge(-0.01))
        self.canvas.bind('<Right>', lambda _event: self.nudge(0.01))
        self.canvas.bind('<space>', self.switch_handle)
        self.input_level = 0
        self.draw()

    def get(self):
        return self.minimum, self.maximum

    def set_minimum(self, value):
        self.minimum = round(max(0, min(self.maximum - 0.01, value)), 4)
        self.changed()

    def set_maximum(self, value):
        self.maximum = round(min(1, max(self.minimum + 0.01, value)), 4)
        self.changed()

    def changed(self):
        self.draw()
        if self.on_change:
            self.on_change()

    def width(self):
        return max(420, self.canvas.winfo_width()) - 32

    def press(self, event):
        self.canvas.focus_set()
        value = (event.x - 16) / self.width()
        self.handle = 'min' if abs(value - self.minimum) <= abs(value - self.maximum) else 'max'
        self.drag(event)

    def drag(self, event):
        value = round((event.x - 16) / self.width(), 2)
        (self.set_minimum if self.handle == 'min' else self.set_maximum)(value)

    def nudge(self, amount):
        if self.handle == 'min':
            self.set_minimum(self.minimum + amount)
        else:
            self.set_maximum(self.maximum + amount)
        return 'break'

    def switch_handle(self, _event):
        self.handle = 'max' if self.handle == 'min' else 'min'
        self.draw()
        return 'break'

    def set_level(self, level):
        self.input_level = max(0, min(1, level))
        width = self.width()
        self.canvas.coords('input', 16 + width * self.input_level, 15, 16 + width * self.input_level, 43)

    def draw(self):
        width = self.width()
        self.value_label.set(f'MIN {self.minimum:.0%}                              MAX {self.maximum:.0%}')
        self.canvas.delete('all')
        self.canvas.create_line(16, 30, width + 16, 30, fill='#2a2a3a', width=8)
        self.canvas.create_line(16 + width * self.minimum, 30, 16 + width * self.maximum, 30, fill=ACCENT, width=8)
        for name, value in [('min', self.minimum), ('max', self.maximum)]:
            x = 16 + width * value
            points = (x - 8, 12, x + 8, 12, x, 28) if name == 'min' else (x - 8, 48, x + 8, 48, x, 32)
            self.canvas.create_polygon(*points, fill=TEXT, outline='#38bdf8' if self.handle == name else PANEL, width=2)
        self.canvas.create_line(0, 0, 0, 0, fill='#4ade80', width=2, tags='input')
        self.canvas.create_text(16, 57, text='0%', anchor='w', fill=MUTED, font=('Courier New', 9))
        self.canvas.create_text(width + 16, 57, text='100%', anchor='e', fill=MUTED, font=('Courier New', 9))
        self.set_level(self.input_level)
