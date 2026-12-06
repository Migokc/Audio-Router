"""Custom HSV/RGB picker built entirely with Tk widgets."""
import colorsys
import tkinter as tk
from color_tools import rgb

BG, PANEL, INK, MUTED, ACCENT = '#0f0f14', '#1a1a24', '#e8e8f0', '#888899', '#6c63ff'


class ColorPicker(tk.Toplevel):
    def __init__(self, parent, initial, title, on_change):
        super().__init__(parent, bg=BG)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.initial = initial
        self.on_change = on_change
        self.updating = False
        self.h, self.s, self.v = colorsys.rgb_to_hsv(*(value / 255 for value in rgb(initial)))
        self.hex_value = tk.StringVar(value=initial)
        self.channels = [tk.IntVar(value=value) for value in rgb(initial)]
        self.message = tk.StringVar(value='Drag the color field or hue strip. Changes preview live.')
        frame = tk.Frame(self, bg=BG, padx=22, pady=18)
        frame.pack()
        tk.Label(frame, text=title.upper(), bg=BG, fg=INK, font=('Courier New', 13, 'bold')).pack(anchor='w', pady=(0, 14))
        self.field = tk.Canvas(frame, width=320, height=200, highlightthickness=0, cursor='crosshair')
        self.field.pack()
        self.field.bind('<Button-1>', self.select_sv)
        self.field.bind('<B1-Motion>', self.select_sv)
        self.hue = tk.Canvas(frame, width=320, height=20, highlightthickness=0, cursor='crosshair')
        self.hue.pack(pady=(10, 14))
        self.hue.bind('<Button-1>', self.select_hue)
        self.hue.bind('<B1-Motion>', self.select_hue)
        strip = tk.PhotoImage(width=320, height=20)
        colors = ['#%02x%02x%02x' % tuple(round(c * 255) for c in colorsys.hsv_to_rgb(x / 320, 1, 1)) for x in range(320)]
        strip.put('{' + ' '.join(colors) + '}', to=(0, 0))
        for y in range(1, 20):
            strip.put('{' + ' '.join(colors) + '}', to=(0, y))
        self.hue_image = strip
        self.hue.create_image(0, 0, image=strip, anchor='nw')
        self.hue_marker = self.hue.create_rectangle(0, 0, 3, 19, outline='white', width=2)
        for name, variable in zip(('R', 'G', 'B'), self.channels):
            row = tk.Frame(frame, bg=BG)
            row.pack(fill='x')
            tk.Label(row, text=name, bg=BG, fg=MUTED, width=2).pack(side='left')
            tk.Scale(row, from_=0, to=255, orient='horizontal', variable=variable, command=self.select_rgb, length=285, bg=BG, fg=INK, troughcolor=PANEL, highlightthickness=0, sliderlength=12).pack(side='left')
        row = tk.Frame(frame, bg=BG)
        row.pack(fill='x', pady=12)
        self.swatch = tk.Label(row, bg=initial, width=7, height=2)
        self.swatch.pack(side='left', padx=(0, 14))
        tk.Entry(row, textvariable=self.hex_value, font=('Courier New', 14), width=11, bg=PANEL, fg=INK, insertbackground=INK, relief='flat').pack(side='left', ipady=6)
        self.hex_value.trace_add('write', self.select_hex)
        tk.Label(frame, textvariable=self.message, bg=BG, fg=MUTED, wraplength=320, justify='left', font=('Courier New', 9)).pack(anchor='w')
        actions = tk.Frame(frame, bg=BG)
        actions.pack(fill='x', pady=(18, 0))
        tk.Button(actions, text='Cancel', command=self.cancel, bg=PANEL, fg=INK, relief='flat', padx=14, pady=7).pack(side='left')
        self.confirm_button = tk.Button(actions, text='Use color', command=self.confirm, bg=ACCENT, fg='white', relief='flat', padx=16, pady=7)
        self.confirm_button.pack(side='right')
        self.bind('<Escape>', lambda _event: self.cancel())
        self.bind('<Return>', lambda _event: self.confirm())
        self.protocol('WM_DELETE_WINDOW', self.cancel)
        self.render_field()
        self.sync(notify=False)
        self.grab_set()
        self.focus_set()

    def render_field(self):
        image = tk.PhotoImage(width=320, height=200)
        rows = []
        for y in range(200):
            rows.append('{' + ' '.join('#%02x%02x%02x' % tuple(round(c * 255) for c in colorsys.hsv_to_rgb(self.h, x / 319, 1 - y / 199)) for x in range(320)) + '}')
        image.put(' '.join(rows))
        self.field_image = image
        self.field.delete('all')
        self.field.create_image(0, 0, anchor='nw', image=image)
        self.marker = self.field.create_oval(0, 0, 10, 10, outline='white', width=2)

    def sync(self, notify=True):
        values = tuple(round(c * 255) for c in colorsys.hsv_to_rgb(self.h, self.s, self.v))
        color = '#%02x%02x%02x' % values
        self.updating = True
        self.hex_value.set(color)
        for variable, value in zip(self.channels, values):
            variable.set(value)
        self.updating = False
        self.swatch.configure(bg=color)
        x, y = self.s * 319, (1 - self.v) * 199
        self.field.coords(self.marker, x - 5, y - 5, x + 5, y + 5)
        x = self.h * 319
        self.hue.coords(self.hue_marker, x - 1, 0, x + 2, 19)
        self.confirm_button.configure(state='normal')
        self.message.set('Drag the color field or hue strip. Changes preview live.')
        if notify:
            self.on_change(color)

    def select_sv(self, event):
        self.s = max(0, min(1, event.x / 319))
        self.v = 1 - max(0, min(1, event.y / 199))
        self.sync()

    def select_hue(self, event):
        self.h = max(0, min(0.999999, event.x / 319))
        self.render_field()
        self.sync()

    def select_rgb(self, _value=None):
        if self.updating:
            return
        self.h, self.s, self.v = colorsys.rgb_to_hsv(*(variable.get() / 255 for variable in self.channels))
        self.render_field()
        self.sync()

    def select_hex(self, *_args):
        if self.updating:
            return
        try:
            values = rgb(self.hex_value.get())
        except ValueError:
            self.confirm_button.configure(state='disabled')
            self.message.set('Enter a complete six-digit HEX color.')
            return
        self.h, self.s, self.v = colorsys.rgb_to_hsv(*(value / 255 for value in values))
        self.render_field()
        self.sync()

    def confirm(self):
        try:
            rgb(self.hex_value.get())
        except ValueError:
            return
        self.on_change(self.hex_value.get())
        self.destroy()

    def cancel(self):
        self.on_change(self.initial)
        self.destroy()
