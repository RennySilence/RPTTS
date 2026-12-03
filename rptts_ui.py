"""Presentation controls shared by the source app and the Windows build."""
import colorsys
import math
import re
import tkinter as tk
from tkinter import ttk


def mark(canvas, ink):
    """Five rounded waveform bars, also used in the Windows icon."""
    canvas.delete("all")
    size = int(canvas["width"])
    for i, length in enumerate((.22, .52, .82, .46, .20)):
        x = size * (.12 + .19 * i)
        canvas.create_line(x, size * (.5 - length / 2), x, size * (.5 + length / 2),
                           width=max(2, round(size * .115)), capstyle="round", fill=ink)


class ColourWheel(ttk.Frame):
    """Hue around the circle, saturation outwards. Commit once per gesture to avoid disk writes while dragging."""

    def __init__(self, parent, diameter, commit, tr):
        super().__init__(parent)
        self.commit = commit
        self.radius = diameter // 2
        self.h = self.s = 0.
        self.value = tk.DoubleVar(value=1.)
        self.hex = tk.StringVar()
        self.canvas = c = tk.Canvas(self, width=2*self.radius+10, height=2*self.radius+10,
                                     highlightthickness=0, cursor="crosshair")
        c.grid(row=0, column=0, columnspan=2)
        # One transparent Tk image per open settings window. Only the marker moves when picking.
        n = self.radius
        self.image = tk.PhotoImage(master=c, width=2*n+1, height=2*n+1)
        for y in range(-n, n+1):
            edge = math.isqrt(n*n-y*y)
            row = [self.rgb(*self.polar(x, y), 1.) for x in range(-edge, edge+1)]
            self.image.put("{" + " ".join(row) + "}", to=(n-edge, n+y))
        c.create_image(5, 5, image=self.image, anchor="nw")
        c.bind("<Button-1>", self.pick)
        c.bind("<B1-Motion>", self.pick)
        c.bind("<ButtonRelease-1>", self.finish)
        ttk.Label(self, text=tr("Brightness")).grid(row=1, column=0, sticky="w")
        self.scale = ttk.Scale(self, from_=0., to=1., variable=self.value, command=self.preview)
        self.scale.grid(row=1, column=1, sticky="ew", pady=8)
        self.scale.bind("<ButtonRelease-1>", self.finish)
        self.scale.bind("<KeyRelease>", self.finish)
        self.sample = tk.Label(self, width=9, relief="flat")
        self.sample.grid(row=2, column=0, sticky="ew", padx=(0, 6))
        entry = ttk.Entry(self, textvariable=self.hex, width=12)
        entry.grid(row=2, column=1, sticky="ew")
        entry.bind("<Return>", self.apply_hex)
        ttk.Button(self, text=tr("Apply hex colour"), command=self.apply_hex).grid(
            row=3, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.columnconfigure(1, weight=1)

    @staticmethod
    def rgb(h, s, v):
        return "#%02X%02X%02X" % tuple(round(255*x) for x in colorsys.hsv_to_rgb(h, s, v))

    def polar(self, x, y):
        return math.atan2(y, x) / math.tau % 1., min(1., math.hypot(x, y)/self.radius)

    def pick(self, event):
        center = self.radius + 5
        self.h, self.s = self.polar(event.x-center, event.y-center)
        self.preview()

    def preview(self, *_):
        colour = self.rgb(self.h, self.s, self.value.get())
        self.hex.set(colour)
        self.sample.configure(bg=colour)
        angle = self.h * math.tau
        r = self.radius * self.s
        x = self.radius+5 + r*math.cos(angle)
        y = self.radius+5 + r*math.sin(angle)
        self.canvas.delete("marker")
        for d, ink in ((5, "black"), (4, "white")):
            self.canvas.create_oval(x-d, y-d, x+d, y+d, outline=ink, width=2, tags="marker")

    def finish(self, _event):
        self.preview()
        self.commit(self.hex.get())

    def apply_hex(self, _event=None):
        colour = self.hex.get().strip().upper().removeprefix("#")
        if re.fullmatch("[0-9A-F]{6}", colour):
            self.commit("#"+colour)
        else:
            self.bell()
            self.preview()

    def sync(self, colour, background):
        self.canvas.configure(bg=background)
        # Retain the hue at black and grey so brightness can be restored.
        if colour != self.rgb(self.h, self.s, self.value.get()):
            h, s, v = colorsys.rgb_to_hsv(*(x/255 for x in bytes.fromhex(colour[1:])))
            if s:
                self.h = h
            if v:
                self.s = s
            self.value.set(v)
        self.preview()
