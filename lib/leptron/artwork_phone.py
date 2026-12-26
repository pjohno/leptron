# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Draw the phone, its screen pulled out to the app's icon, on the generated
wide cover, and the phone and an old computer running the app on the hero. An
app's own TV banner is never drawn on.

The pictures come from scripts/make-phone-art.py and make-hero-art.py, which
have the same geometry."""

from contextlib import ExitStack
import ctypes as c
import os
from pathlib import Path
from sys import byteorder

PHONE = Path(__file__).with_name("phone.png")
HERO_BACK = PHONE.with_name("hero-back.png")    # the phone and the monitor's lit screen
HERO_FRONT = PHONE.with_name("hero-front.png")  # the computer, its screen open, and the lines to it
SCALE, CORNER = 1.22, (244, 24)       # pixels per phone unit; the face's top left corner
U, V = (.955, .235), (-.262, .965)    # the face's own right and down
CENTRE, GO, ICON = (162, 315), (-77, -38), 151  # where the screen is pulled from, how far, and its size there
HERO = (1430, 46)                     # the phone's top left corner on the hero
SCREEN = (8.2155, .9220, 0, 8.4155, 948, 328.43)  # the monitor's right and down, and its screen's centre
GLASS = (32.6, 22.7)                  # the screen's size there
SOLID = .7                            # an icon with this much of its box filled is a tile, not a loose shape
ATOP = 5                              # CAIRO_OPERATOR_ATOP


class Matrix(c.Structure):
    _fields_ = [(name, c.c_double) for name in ("xx", "yx", "xy", "yy", "x0", "y0")]


class Cairo:
    """The few cairo calls needed; surfaces and contexts go with the stack."""

    def __init__(self, lib, stack):
        self.lib, self.stack = lib, stack

    def __call__(self, name, *args, result=None):
        kinds = {float: c.c_double, int: c.c_int, bytes: c.c_char_p}
        func = getattr(self.lib, "cairo_" + name)
        func.restype, func.argtypes = result, [kinds.get(type(arg), c.c_void_p) for arg in args]
        return func(*args)

    def surface(self, value):
        value = c.c_void_p(value)
        self.stack.callback(self, "surface_destroy", value)
        if self("surface_status", value, result=c.c_int):
            raise ValueError("Cannot open or create an artwork image")
        return value

    def load(self, path):
        return self.surface(self("image_surface_create_from_png", os.fsencode(path), result=c.c_void_p))

    def new(self, width, height):
        return self.surface(self("image_surface_create", 0, width, height, result=c.c_void_p))

    def context(self, surface):
        value = c.c_void_p(self("create", surface, result=c.c_void_p))
        self.stack.callback(self, "destroy", value)
        return value

    def width(self, surface):
        return self("image_surface_get_width", surface, result=c.c_int)

    def save(self, surface, path):
        if self("surface_write_to_png", surface, os.fsencode(path), result=c.c_int):
            raise OSError("Cannot write generated " + path.name)

    def image(self, cr, surface, x, y, size):
        """SURFACE at X, Y, scaled to SIZE wide."""
        scale = size / self.width(surface)
        self("save", cr)
        self("translate", cr, float(x), float(y))
        self("scale", cr, scale, scale)
        self("set_source_surface", cr, surface, 0.0, 0.0)
        self("pattern_set_filter", c.c_void_p(self("get_source", cr, result=c.c_void_p)), 2)  # BEST
        self("paint", cr)
        self("restore", cr)

    def bounds(self, surface):
        """The visible part of SURFACE: x, y, width, height, and how much of
        that box is filled."""
        width, height = self.width(surface), self("image_surface_get_height", surface, result=c.c_int)
        copy = self.new(width, height)  # always has an alpha channel
        cr = self.context(copy)
        self("set_source_surface", cr, surface, 0.0, 0.0)
        self("paint", cr)
        self("surface_flush", copy)
        stride = self("image_surface_get_stride", copy, result=c.c_int)
        data = c.string_at(self("image_surface_get_data", copy, result=c.c_void_p), stride * height)
        alpha = data[3 if byteorder == "little" else 0::4].translate(bytes(value > 40 for value in range(256)))
        rows = [alpha[start:start + width] for start in range(0, len(alpha), stride // 4)]
        used = [y for y, row in enumerate(rows) if 1 in row]
        if not used:
            return 0, 0, width, height, 0
        left = min(rows[y].index(1) for y in used)
        right = max(rows[y].rindex(1) for y in used) + 1
        box = right - left, used[-1] + 1 - used[0]
        return (left, used[0], *box, alpha.count(1) / (box[0] * box[1]))

    def darkened(self, surface):
        """A copy of a square SURFACE at half its brightness."""
        copy = self.new(self.width(surface), self.width(surface))
        cr = self.context(copy)
        self("set_source_surface", cr, surface, 0.0, 0.0)
        self("paint", cr)
        self("set_operator", cr, ATOP)
        self("set_source_rgba", cr, 0.0, 0.0, 0.0, .5)
        self("paint", cr)
        return copy


def draw(cairo, canvas, icon, corner, scale):
    """The phone with its top left corner at CORNER, SCALE pixels a unit."""
    cr = cairo.context(canvas)
    phone = cairo.load(PHONE)
    ratio = scale / SCALE
    cairo.image(cr, phone, corner[0] - CORNER[0] * ratio, corner[1] - CORNER[1] * ratio,
                cairo.width(phone) * ratio)
    pop(cairo, cr, icon, corner, scale)


def pop(cairo, cr, icon, corner, scale):
    """The app's ICON, pulled out of the phone at CORNER."""
    # Darker copies behind the icon are its thickness.
    dark = cairo.darkened(icon)
    for depth in range(int(5 * scale), -1, -1):
        cairo("save", cr)
        matrix = Matrix(*(value * scale for value in (*U, *V)),
                        corner[0] + GO[0] * scale + depth, corner[1] + GO[1] * scale + depth * .35)
        cairo("transform", cr, c.pointer(matrix))
        cairo.image(cr, dark if depth else icon, CENTRE[0] - ICON / 2, CENTRE[1] - ICON / 2, ICON)
        cairo("restore", cr)


def run(cairo, cr, icon):
    """The app's ICON on the monitor. A tile fills the screen, stretched to its
    shape; a loose shape keeps its own on the lit screen."""
    x, y, width, height, filled = cairo.bounds(icon)

    def show(across, down):
        cairo("save", cr)
        cairo("scale", cr, across / width, down / height)
        cairo("translate", cr, -x - width / 2, -y - height / 2)
        cairo("set_source_surface", cr, icon, 0.0, 0.0)
        cairo("pattern_set_filter", c.c_void_p(cairo("get_source", cr, result=c.c_void_p)), 2)  # BEST
        cairo("paint", cr)
        cairo("restore", cr)

    # A little larger than the glass, whose edge the picture of the computer covers.
    wide, high = (size + 1 for size in GLASS)
    cairo("save", cr)
    cairo("transform", cr, c.pointer(Matrix(*SCREEN)))
    cairo("rectangle", cr, -wide / 2, -high / 2, wide, high)
    cairo("clip", cr)
    if filled >= SOLID:
        show(wide, high * 2.2)  # a tile's round corners show the colours of its sides
        show(wide, high)
    else:
        fit = min(GLASS[0] / width, GLASS[1] / height) * .9
        show(width * fit, height * fit)
    cairo("restore", cr)


def shaded(colour, amount):
    """One of the report's "#rrggbb" colours, darkened as the APK reader does."""
    return [int(colour[i:i + 2], 16) / 255 * (1 - amount) for i in (1, 3, 5)]


def decorate(lib, folder, colours, banner):
    """Add the phone and computer to hero.png, and redraw horizontal.png as the icon, room
    for the name, and the phone unless it shows the app's own BANNER."""
    with ExitStack() as stack:
        cairo = Cairo(lib, stack)
        icon = cairo.load(folder / "icon.png")
        hero = cairo.load(folder / "hero.png")
        cr = cairo.context(hero)
        cairo.image(cr, cairo.load(HERO_BACK), 0, 0, 1920)
        pop(cairo, cr, icon, HERO, SCALE)
        run(cairo, cr, icon)
        cairo.image(cr, cairo.load(HERO_FRONT), 0, 0, 1920)
        cairo.save(hero, folder / "hero.png")
        if banner:
            return
        wide = cairo.new(920, 430)
        cr = cairo.context(wide)
        fill = c.c_void_p(cairo("pattern_create_linear", 0.0, 0.0, 0.0, 430.0, result=c.c_void_p))
        stack.callback(cairo, "pattern_destroy", fill)
        for offset, colour, amount in ((0.0, colours[0], .25), (1.0, colours[1], .35)):
            cairo("pattern_add_color_stop_rgb", fill, offset, *shaded(colour, amount))
        cairo("set_source", cr, fill)
        cairo("paint", cr)
        cairo.image(cr, icon, 44, 40, 170)
        draw(cairo, wide, icon, (646, 34), .86)
        cairo.save(wide, folder / "horizontal.png")
