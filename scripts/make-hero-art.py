#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Draw the two layers of the generated Steam hero, lib/leptron/hero-*.png.

    make-hero-art.py LEPTON.png LEPTRON.png LEPTRONATOR.png BACK.png FRONT.png

BACK is the phone and the monitor's lit screen. Leptron puts the app's icon on
both. FRONT goes over that: an old computer, its screen left open but for scan
lines and reflections, and the net of lines running from the phone's screen,
over the icon, into the socket on the monitor.

The logos and requirements are make-phone-art.py's, which draws the phone.
Only maintainers run this. lib/leptron/artwork_phone.py has the same HERO and
monitor screen; main() prints the numbers it needs.
"""
import importlib.util
import math
from pathlib import Path
import sys

import cairo
from PIL import Image, ImageFilter

spec = importlib.util.spec_from_file_location("phone_art", Path(__file__).with_name("make-phone-art.py"))
art = importlib.util.module_from_spec(spec)
spec.loader.exec_module(art)
rr, lin, hexc, poly = art.rr, art.lin, art.hexc, art.poly

WIDTH, HEIGHT, FINE = 1920, 620, 2          # drawn FINE times larger
HERO, SCALE = (1430, 46), art.SCALE         # the phone's top left corner
CYAN = "#99ffff"

# ---- The computer is a small scene seen from above and its left, without
# perspective: x right, y up, z towards us, from the ground under the monitor.
TURN, TILT, UNIT, ORIGIN = math.radians(21), math.radians(17), 8.8, (948, 506)


def pt(x, y, z):
    near = x * math.sin(TURN) + z * math.cos(TURN)
    return (ORIGIN[0] + UNIT * (x * math.cos(TURN) - z * math.sin(TURN)),
            ORIGIN[1] + UNIT * (near * math.sin(TILT) - y * math.cos(TILT)))


def plane(at, right, down):
    a, b, c = pt(*at), pt(*map(sum, zip(at, right))), pt(*map(sum, zip(at, down)))
    return cairo.Matrix(b[0] - a[0], b[1] - a[1], c[0] - a[0], c[1] - a[1], *a)


def front(z):
    """Facing us, with y downwards: heights are negative."""
    return plane((0, 0, z), (1, 0, 0), (0, -1, 0))


def level(y):
    return plane((0, y, 0), (1, 0, 0), (0, 0, 1))


def beige(v, shade=.87):
    return min(1, v), min(1, v) * .965, min(1, v) * shade


def across(x0, y0, x1, y1, *stops):
    fill = cairo.LinearGradient(x0, y0, x1, y1)
    for offset, v in stops:
        fill.add_color_stop_rgb(offset, *beige(v))
    return fill


def glow(x, y, r0, r1, *stops):
    fill = cairo.RadialGradient(x, y, r0, x, y, r1)
    for offset, *colour in stops:
        fill.add_color_stop_rgba(offset, *colour)
    return fill


def block(c, matrix, box, source):
    """A rounded BOX (x, y, width, height, radius) on a plane."""
    c.save()
    c.transform(matrix)
    rr(c, *box)
    c.set_source(source if isinstance(source, cairo.Pattern) else cairo.SolidPattern(*source))
    c.fill()
    c.restore()


def line(c, points, colour, width, alpha=1, cap=cairo.LINE_CAP_ROUND):
    poly(c, *points)
    c.set_source_rgba(*hexc(colour), alpha)
    c.set_line_width(width)
    c.set_line_cap(cap)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    c.stroke()


def canvas():
    surface = art.surf(WIDTH * FINE, HEIGHT * FINE)
    c = cairo.Context(surface)
    c.scale(FINE, FINE)
    return surface, c


def shadow(c, boxes, radius, alpha):
    surface, q = canvas()
    for box in boxes:
        block(q, level(0), box, (0, 0, 0))
    image = Image.frombuffer("RGBA", (WIDTH * FINE, HEIGHT * FINE), bytes(surface.get_data()), "raw", "RGBA",
                             surface.get_stride(), 1).filter(ImageFilter.GaussianBlur(radius * FINE))
    c.save()
    c.identity_matrix()
    c.set_source_surface(cairo.ImageSurface.create_for_data(bytearray(image.tobytes()), cairo.FORMAT_ARGB32,
                                                            *image.size))
    c.paint_with_alpha(alpha)
    c.restore()


# ---- monitor
BOTTOM, TOP, HALF = 5, 36, 20.5
GLASS = (-16.3, 3.55 - TOP, 32.6, 22.7)     # 4:3 with its bulge; x, y, width, height on front(0)
MIDDLE = GLASS[1] + GLASS[3] / 2


def case(t):
    """Behind the bezel, T from 0 to 1 at the back: half width, bottom, top, z."""
    e = max(0, (t - .22) / .78)
    e = e * e * (3 - 2 * e)
    return HALF - 1.2 - 6.3 * e, BOTTOM + 1 + 3.5 * e, TOP - 1 - 5.5 * e, -5 - 27 * t


def stand(c):
    for i in range(56):
        y = i / 10
        r = 13 if y < 1.6 else 9 - 1.2 * math.sin((y - 1.6) / 4 * math.pi)
        v = .80 if y < 1.5 else .62 + .03 * y
        block(c, level(y), (-r, -15 - r * .78, 2 * r, 2 * r * .78, r * .5),
              across(-r, 0, r, 0, (0, v * .98), (.45, v), (1, v * .62)))


def monitor(c):
    for i in range(260, -1, -1):
        w, low, high, z = case(i / 260)
        lit = 1 - .16 * i / 260
        block(c, front(z), (-w, -high, 2 * w, high - low, 2.2),
              across(0, -high, w, -low, (0, .93 * lit), (.16, .90 * lit), (.30, .70 * lit), (1, .52 * lit)))
    for i in range(7):  # vents
        w, low, high, z = case(.30 + .065 * i)
        line(c, [pt(-w * .62, high, z), pt(w * .62, high, z)], "#5d584b", 1.7, .8)
        line(c, [pt(w, low + (high - low) * .45, z), pt(w, low + (high - low) * .86, z)], "#38352d", 1.7, .75)


def glass(c, bulge=.75):
    x, y, w, h = GLASS
    r, s, b = 1.6, bulge * .5, bulge * .6
    c.new_path()
    c.move_to(x + r, y)
    c.curve_to(x + w * .33, y - b, x + w * .67, y - b, x + w - r, y)
    c.curve_to(x + w - .3, y, x + w, y + .3, x + w, y + r)
    c.curve_to(x + w + s, y + h * .33, x + w + s, y + h * .67, x + w, y + h - r)
    c.curve_to(x + w, y + h - .3, x + w - .3, y + h, x + w - r, y + h)
    c.curve_to(x + w * .67, y + h + b, x + w * .33, y + h + b, x + r, y + h)
    c.curve_to(x + .3, y + h, x, y + h - .3, x, y + h - r)
    c.curve_to(x - s, y + h * .67, x - s, y + h * .33, x, y + r)
    c.curve_to(x, y + .3, x + .3, y, x + r, y)
    c.close_path()


def bezel(c):
    box = (-HALF, -TOP, 2 * HALF, TOP - BOTTOM, 1.8)
    for i in range(61):
        block(c, front(i / 12 - 5), box, across(0, -TOP, HALF, -BOTTOM, (0, .98), (.12, .95), (.25, .74), (1, .56)))
    c.save()
    c.transform(front(0))
    rr(c, *box)
    c.set_source(lin(-HALF, -TOP, HALF, -BOTTOM, (0, "#f7f1de"), (.5, "#e6dfc9"), (1, "#cfc7ae")))
    c.fill()
    rr(c, .12 - HALF, .12 - TOP, 2 * HALF - .24, TOP - BOTTOM - .24, 1.7)
    c.set_source_rgba(1, 1, 1, .55)
    c.set_line_width(.2)
    c.stroke()
    for i in range(8):  # the recess round the glass
        d = i * .16
        rr(c, d - 17.7, 2.3 - TOP + d, 35.4 - 2 * d, 25.2 - 2 * d, 2.4 - d * .4)
        c.set_source_rgb(*beige(.62 - .045 * i, .86))
        c.fill()
    # The screen stays open for the app's icon, under what the glass adds.
    glass(c)
    c.set_operator(cairo.OPERATOR_CLEAR)
    c.fill_preserve()
    c.set_operator(cairo.OPERATOR_OVER)
    c.save()
    c.clip()
    x, y, w, h = GLASS
    c.set_source_rgba(0, 0, .05, .16)
    for i in range(60):
        c.rectangle(x - 1, y - 1 + .42 * i, w + 2, .2)
    c.fill()
    c.set_source(glow(0, MIDDLE, 10, 21.5, (0, 0, 0, 0, 0), (1, 0, 0, .02, .6)))
    c.paint()
    c.move_to(x - 1, y - 1)
    c.line_to(x + 14, y - 1)
    c.curve_to(x + 9, y + 6, x + 6, y + 12, x + 3.5, y + h + 1)
    c.line_to(x - 1, y + h + 1)
    c.close_path()
    c.set_source(lin(x, y, x + 6, y + h * .9, (0, "#ffffff", .30), (1, "#ffffff", .02)))
    c.fill()
    c.restore()
    y = -BOTTOM - 2.05  # power button, its light, and the knobs
    rr(c, 13.6, y - .8, 3.6, 1.7, .35)
    c.set_source(lin(0, y - .8, 0, y + .9, (0, "#fbf6e6"), (1, "#bdb59c")))
    c.fill_preserve()
    c.set_source_rgb(*hexc("#8d8670"))
    c.set_line_width(.12)
    c.stroke()
    art.circ(c, 12.1, y, .42)
    c.set_source_rgb(*hexc("#5dff7a"))
    c.fill()
    art.circ(c, 12.1, y, 1.5)
    c.set_source(glow(12.1, y, .2, 1.5, (0, .4, 1, .5, .6), (1, .4, 1, .5, 0)))
    c.fill()
    for i in range(4):
        art.circ(c, 1.7 * i - 15.6, y, .5)
        c.set_source_rgb(*hexc("#a79f88"))
        c.fill()
    c.restore()


def screen(c):
    """The lit screen behind the icon, a little larger than the glass."""
    x, y, w, h = GLASS
    c.save()
    c.transform(front(0))
    c.rectangle(x - .8, y - .8, w + 1.6, h + 1.6)
    c.clip()
    c.set_source(glow(0, MIDDLE, 1, 20, (0, *hexc("#2f7fe0"), 1), (.55, *hexc("#17479c"), 1),
                      (1, *hexc("#081a44"), 1)))
    c.paint()

    def bulged(u, v):
        q = 1.15 * (1 - .00035 * (u * u + v * v))
        return u * q, MIDDLE + v * q
    c.set_line_width(.13)
    c.set_source_rgba(*hexc(CYAN), .42)
    for i in range(-9, 10):
        poly(c, *(bulged(i * 2.1, j * .7 - 14) for j in range(41)))
        c.stroke()
        poly(c, *(bulged(j * .95 - 19, i * 2.1) for j in range(41)))
        c.stroke()
    c.restore()


# ---- keyboard and mouse
KEYS = (-23, 7.5, 43, 15.5)                 # x, z, width, depth
MOUSE = (-30.5, 15)
ROWS = ((1.9,) * 13 + (3.6,), (2.8,) + (1.9,) * 12 + (2.7,), (3.3,) + (1.9,) * 11 + (4.1,),
        (4.2,) + (1.9,) * 10 + (5.1,), (2.6, 2.6, 2.6, 12.6, 2.6, 2.6, 2.7))


def keyboard(c):
    x0, z0, w, d = KEYS

    def slope(rise):
        def y(z): return 2.6 - 1.3 * (z - z0) / d + rise
        return plane((0, y(0), 0), (1, 0, 0), (0, y(1) - y(0), 1))

    def key(x, z, w, dark):
        d, v = 1.95, .44 if dark else .60
        for i in range(9):
            m = .02 * i
            block(c, slope(.75 * i / 8), (x + .08 + m, z + .08 + m * .6, w - .16 - 2 * m, d - .16 - 1.6 * m, .28),
                  beige(v + .1 * i / 8, .88))
        block(c, slope(.78), (x + .26, z + .2, w - .52, d - .46, .25),
              lin(x, z, x + w, z + d, *(((0, "#c9c1ab"), (1, "#aca48d")) if dark else
                                        ((0, "#fffaea"), (1, "#e2dac3")))))
    for i in range(27):
        block(c, slope(1.35 * (i / 26 - 1)), (*KEYS, 1), beige(.52 + .12 * i / 26))
    block(c, slope(0), (*KEYS, 1), lin(x0, z0, x0 + w, z0 + d, (0, "#f3edda"), (1, "#d8d0b8")))
    block(c, slope(0), (x0 + .8, z0 + 3.4, w - 1.6, d - 4.3, .5), hexc("#a49c85"))
    for r, row in enumerate(ROWS):
        x, z = x0 + 1.2, z0 + 3.8 + r * 2.05
        for size in row:
            key(x, z, size, size not in (1.9, 12.6))
            x += size
        for i in range(4):
            key(x0 + 31.9 + i * 2.45, z, 2.4, r == 0 or i == 3)
    for i in range(3):
        block(c, slope(.02), (x0 + w - 9 + 2.2 * i, z0 + 1.4, 1, .5, .2), hexc("#8b846f" if i else "#57e070"))


def mouse(c):
    x0, z0 = MOUSE
    for i in range(61):
        f = i / 60
        s = math.sqrt(1 - f ** 2.6)
        w, d, v = 3.1 * (.35 + .65 * s) if i < 60 else 1, 4.9 * (.30 + .70 * s), .60 + .36 * f
        block(c, level(3 * f), (x0 - w, z0 - d, 2 * w, 2 * d, w * .95),
              across(x0 - w, z0 - d, x0 + w, z0 + d * .6, (0, v * 1.06), (.6, v), (1, v * .84)))

    def shell(x, z):
        q = min(1, (x / 3.1) ** 2 + (z / 4.9) ** 2)
        return pt(x0 + x, 3 * (1 - q ** 1.35) ** (1 / 2.6), z0 + z)
    line(c, [shell(i / 10, -1.3) for i in range(-29, 30)], "#5d5745", 1.3, .9)
    line(c, [shell(0, -1.3 - i / 10) for i in range(34)], "#5d5745", 1.3, .9)


def cord(c):
    a, b = pt(MOUSE[0], 1, MOUSE[1] - 4.6), pt(-12, .6, -14)
    points = [bezier((a, (a[0] + 16, a[1] - 62), (b[0] - 70, b[1] - 34), b), i / 60) for i in range(61)]
    line(c, points, "#6d6754", 3.6)
    line(c, points, "#cfc7b0", 2.2)


# ---- the net
STEPS = 90


def bezier(p, t):
    s = 1 - t
    return tuple(s ** 3 * p[0][i] + 3 * s * s * t * p[1][i] + 3 * s * t * t * p[2][i] + t ** 3 * p[3][i]
                 for i in (0, 1))


def on_screen(x, y):
    """Where the phone's pulled screen has X, Y; as part() in make-phone-art.py."""
    def outside(cx, cy, w, h, r):
        qx, qy = abs(x - cx) - w + r, abs(y - cy) - h + r
        return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r
    p = art.PULL
    (ax, ay), half = p["at"], p["half"]
    d = max(outside(ax, ay, half, half, half * .45), 0)
    edge = max(-outside(art.W / 2, art.H / 2, art.W / 2 - 10, art.H / 2 - 10, 36), 0)
    z = max(0, min(1, 1 - d / (d + min(edge, max(p["reach"] - d, 0)) + 1e-6))) ** p["power"]
    px, py = ax + (x - ax) * (1 + p["grow"] * z), ay + (y - ay) * (1 + p["grow"] * z)
    return tuple(HERO[i] + SCALE * (px * art.U[i] + py * art.V[i] + p["go"][i] * z) for i in (0, 1))


def net(c):
    """Lines off the phone's screen, right of and below the icon, that cross
    over it and come down on the left and front edges of a square socket."""
    _, _, high, z = case(.80)
    half, top = 2.5, high + 1.5
    for size, y0, y1, v in ((half + .55, high - .1, high + .5, .33), (half, high + .5, top, .42)):
        for i in range(25):
            a, b = (("#" + "%02x" % int(255 * (v + .1 * i / 24 + extra)) * 3) for extra in (.1, 0))
            block(c, plane((0, y0 + (y1 - y0) * i / 24, z), (1, 0, 0), (0, 0, 1)),
                  (-size, -size, 2 * size, 2 * size, .35), lin(-size, 0, size, 0, (0, a), (1, b)))
    block(c, plane((0, top, z), (1, 0, 0), (0, 0, 1)), (.3 - half, .3 - half, 2 * half - .6, 2 * half - .6, .2),
          hexc("#0c2a66"))

    (ax, ay), n = art.PULL["at"], 6
    far = 15 * n + 7.5
    starts = []  # a point, the next one along its line, and how visible it is there
    for y in (ay + 15 * i + 7.5 for i in range(-4, n + 1)):
        starts.append(((ax + far, y), (ax + far - 6, y), max(0, min(1, (y - 215) / 85))))
    for x in (ax + 15 * i + 7.5 for i in range(n - 1, -n - 1, -1)):
        starts.append(((x, ay + far), (x, ay + far - 6), 1))
    last = len(starts) - 1
    slant = [-art.U[i] - art.V[i] for i in (0, 1)]
    slant = [v / math.hypot(*slant) for v in slant]
    lines = []
    for k, (start, following, seen) in enumerate(starts):
        s = k / last
        a, b = on_screen(*start), on_screen(*following)
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        own = min(1, abs(k - n - 3.5) / 7)  # lines near the corner leave at a slant
        own = own * own * (3 - 2 * own)
        reach, own = 70 + 40 * own, .25 + .75 * own
        leave = [a[i] + reach * ((b[i] - a[i]) / length * own + slant[i] * (1 - own)) for i in (0, 1)]
        end = pt(-half, top, z - half + 4 * half * s) if s < .5 else pt(4 * half * (s - .5) - half, top, z + half)
        curve = (a, leave, (end[0] + 70 - 45 * s, end[1] - 205 + 100 * s), end)
        lines.append(([bezier(curve, t / STEPS) for t in range(STEPS + 1)], seen))

    # A sheet between them: clear over the phone and icon, blue towards the socket.
    c.set_antialias(cairo.ANTIALIAS_NONE)
    for k in range(last):
        m = .5 + .32 * math.sin(k / last * math.pi * 2.4 + .3)
        for t in range(40, STEPS):
            f = min(1, (t - 40) / 34)
            poly(c, lines[k][0][t], lines[k + 1][0][t], lines[k + 1][0][t + 1], lines[k][0][t + 1])
            c.close_path()
            c.set_source_rgba(.05 + .12 * m, .18 + .34 * m, .48 + .42 * m, .80 * f * f * (3 - 2 * f))
            c.fill()
    c.set_antialias(cairo.ANTIALIAS_BEST)
    for points, seen in lines:
        for t in range(STEPS):
            q = t / STEPS
            late = max(0, q - .55) / .45
            line(c, points[t:t + 2], CYAN, 1.25 - .35 * late,
                 (.56 - .20 * late) * min(1, (t + 1) / 16) * (seen + (1 - seen) * min(1, q * 2.5)),
                 cairo.LINE_CAP_BUTT)
    for t in range(5, STEPS, 5):
        for k in range(last):
            seen = lines[k][1]
            line(c, [lines[k][0][t], lines[k + 1][0][t]], CYAN, 1,
                 .30 * min(1, t / 16) * (seen + (1 - seen) * min(1, t / 36)))


def save(surface, path):
    image = Image.frombuffer("RGBA", (WIDTH * FINE, HEIGHT * FINE), bytes(surface.get_data()), "raw", "BGRa",
                             surface.get_stride(), 1)
    image.resize((WIDTH, HEIGHT), Image.LANCZOS).save(path, optimize=True)


def main():
    back, c = canvas()
    art.LINES = False
    phone = art.picture()
    art.image(c, phone, HERO[0] - art.CORNER[0], HERO[1] - art.CORNER[1], *art.SIZE)
    screen(c)
    save(back, sys.argv[4])

    over, c = canvas()
    x, z, w, d = KEYS
    shadow(c, ((-14, -30, 31, 27, 8), (x + .5, z + .5, w + 2, d + 1, 1.5),
               (MOUSE[0] - 2.6, MOUSE[1] - 4, 6.6, 9.6, 3)), 7, .55)
    shadow(c, ((-22, -34, 48, 38, 10),), 20, .35)
    for part in (cord, stand, monitor, net, bezel, keyboard, mouse):
        part(c)
    save(over, sys.argv[5])
    m = front(0)
    print("SCREEN = %.4f, %.4f, %.4f, %.4f, %.2f, %.2f; GLASS = %s, %s" % (
        m.xx, m.yx, m.xy, m.yy, *m.transform_point(0, MIDDLE), *GLASS[2:]))


if __name__ == "__main__":
    main()
