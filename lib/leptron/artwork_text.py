# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Label generated Steam artwork with the desktop's Unicode font stack."""

from contextlib import ExitStack
import ctypes as c
import os

from leptron import artwork_phone


def display_title(name):
    """Fit 20 characters including dots and break at the most balanced space."""
    title = " ".join((name or "").split())
    if len(title) > 20:
        title = title[:17].rstrip() + "..."
    spaces = [i for i, char in enumerate(title) if char == " "]
    if not spaces:
        return title
    split = min(spaces, key=lambda i: abs(i - (len(title) - 1) / 2))
    return title[:split] + "\n" + title[split + 1:]


def label(folder, title, colours, banner=None):
    """Name the portrait, logo and wide cover, and add the phone to the wide
    cover, and it and a computer to the hero. The app's own TV BANNER stays as it is. Keep the original
    images if the desktop lacks Pango/Cairo."""
    try:
        lib = c.CDLL("libpangocairo-1.0.so.0")
    except OSError:
        return False

    ptr, integer, number, string = c.c_void_p, c.c_int, c.c_double, c.c_char_p

    def bind(name, result, *args):
        func = getattr(lib, name)
        func.restype, func.argtypes = result, args
        return func

    def draw(filename, portrait=False, wide=False):
        path = folder / filename
        with ExitStack() as stack:
            destroy = bind("cairo_surface_destroy", None, ptr)
            image = bind("cairo_image_surface_create_from_png", ptr, string)(os.fsencode(path))
            stack.callback(destroy, image)
            if bind("cairo_surface_status", integer, ptr)(image):
                raise ValueError("Cannot open generated " + filename)
            # The portrait stays 600 x 900. Extend the transparent logo to
            # the right of its original 400 x 400 icon, trimming unused space.
            width, height = (532, 196) if portrait else (310, 170) if wide else (800, 360)
            layout = bind("pango_layout_new", ptr, ptr)
            fontmap = bind("pango_cairo_font_map_get_default", ptr)()
            context = bind("pango_font_map_create_context", ptr, ptr)(fontmap)
            unref = bind("g_object_unref", None, ptr)
            stack.callback(unref, context)
            text = layout(context)
            stack.callback(unref, text)
            bind("pango_layout_set_text", None, ptr, string, integer)(text, title.encode("utf-8"), -1)
            bind("pango_layout_set_alignment", None, ptr, integer)(text, int(portrait))
            font = bind("pango_font_description_from_string", ptr, string)(b"Sans Bold")
            stack.callback(bind("pango_font_description_free", None, ptr), font)
            size = bind("pango_font_description_set_absolute_size", None, ptr, number)
            apply = bind("pango_layout_set_font_description", None, ptr, ptr)
            measure = bind("pango_layout_get_pixel_size", None, ptr, ptr, ptr)
            w, h = integer(), integer()
            # Measure unwrapped lines. Shrink wide words without introducing
            # another line or changing the chosen break.
            pixels = 48 if portrait else 66 if wide else 100
            while True:
                size(font, pixels * 1024)
                apply(text, font)
                measure(text, c.byref(w), c.byref(h))
                if w.value <= width and h.value <= height:
                    break
                if pixels <= 1:
                    raise ValueError("Cannot fit artwork title")
                scale = min(width / max(1, w.value), height / max(1, h.value))
                pixels = max(1, int(pixels * scale))
            if portrait:
                bind("pango_layout_set_width", None, ptr, integer)(text, width * 1024)

            canvas = image
            if not (portrait or wide):
                canvas = bind("cairo_image_surface_create", ptr, integer, integer, integer)(0, 464 + w.value, 400)
                stack.callback(destroy, canvas)
            cr = bind("cairo_create", ptr, ptr)(canvas)
            stack.callback(bind("cairo_destroy", None, ptr), cr)
            if not (portrait or wide):
                bind("cairo_set_source_surface", None, ptr, ptr, number, number)(cr, image, 0, 0)
                bind("cairo_paint", None, ptr)(cr)
            left, top = ((34, 670) if portrait else (240, 125 - h.value / 2) if wide
                         else (432, (400 - h.value) / 2))
            colour = bind("cairo_set_source_rgba", None, ptr, number, number, number, number)
            move = bind("cairo_move_to", None, ptr, number, number)
            show = bind("pango_cairo_show_layout", None, ptr, ptr)
            if wide:  # a shadow, for pale backgrounds
                colour(cr, 0, 0, 0, .45)
                move(cr, left + 2, top + 3)
                show(cr, text)
            colour(cr, 1, 1, 1, 1)
            move(cr, left, top)
            show(cr, text)
            if bind("cairo_surface_write_to_png", integer, ptr, string)(canvas, os.fsencode(path)):
                raise OSError("Cannot write generated " + filename)

    draw("portrait.png", portrait=True)
    draw("logo.png")
    artwork_phone.decorate(lib, folder, colours, banner)
    if not banner:
        draw("horizontal.png", wide=True)
    return True
