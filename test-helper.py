#!/usr/bin/env python3
"""Self-check for helper.py's file checks and shape matching: python3 test-helper.py"""
import os, socket, struct, tempfile, threading

os.environ.setdefault("XDG_RUNTIME_DIR", "/nonexistent")
os.environ.setdefault("HYPRLAND_INSTANCE_SIGNATURE", "test")
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "helper.py")).read()
h = {"__name__": "helper"}
exec(src.split("\nos.makedirs(out_dir")[0], h)  # the functions, not the main loop
tmp = tempfile.mkdtemp()
h["out_dir"] = tmp


def xcur(*images, pad=0):
    """An xcursor file holding one image per (w, h, xhot, yhot), with real pixels unless pad < 0."""
    toc, body, pos = b"", b"", 16 + 12 * len(images)
    for w, hh, x, y in images:
        toc += struct.pack("<III", 0xFFFD0002, w, pos)
        img = struct.pack("<9I", 36, 0xFFFD0002, w, 1, w, hh, x, y, 0)
        img += b"\x80" * (w * hh * 4 if pad >= 0 else 16)
        body += img
        pos += len(img)
    return b"Xcur" + struct.pack("<III", 16, 0x10000, len(images)) + toc + body + b"\0" * pad


def put(name, data):
    path = os.path.join(tmp, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


# a good file parses; pixels land inside it
data, imgs = h["xcursor_images"](put("ok", xcur((24, 24, 5, 1))))
assert imgs == [(24, 24, 5, 1, 16 + 12 + 36)], imgs
# too big, truncated table, absurd size, hotspot outside, pixels past the end: refused
assert h["xcursor_images"](put("big", xcur((24, 24, 5, 1), pad=h["MAX_FILE"]))) is None
assert h["xcursor_images"](put("toc", b"Xcur" + struct.pack("<III", 16, 0, 1000))) is None
assert h["xcursor_images"](put("huge", xcur((100000, 100000, 0, 0), pad=-1)))[1] == []
assert h["xcursor_images"](put("hot", xcur((24, 24, 30, 1))))[1] == []
assert h["xcursor_images"](put("short", xcur((24, 24, 5, 1), pad=-1)))[1] == []

# a theme name never leaves the icon directories
for bad in ("../x", "a/b", "..", ".hidden"):
    os.environ["XCURSOR_THEME"] = bad
    assert h["theme_cursors"]() is None, bad

# a symlink where the PNG goes is replaced, never followed
victim = put("victim", b"keep")
os.symlink(victim, os.path.join(tmp, "x.png"))
h["write_png"]("x.png", b"\0" * 4, 1, 1)
assert open(victim, "rb").read() == b"keep" and not os.path.islink(os.path.join(tmp, "x.png"))

# shared hotspot: the preferred name wins over the alphabetical one
theme = os.path.join(tmp, "cursors")
os.mkdir(theme)
for name in ("crosshair", "xterm"):
    with open(os.path.join(theme, name), "wb") as f:
        f.write(xcur((24, 24, 12, 12)))
assert h["shape_index"](theme)[(24, 12, 12)][0].endswith("/xterm")

# a fake compositor: the cursor's hotspot picks the theme shape, an unknown one falls back to the arrow
os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"] = tmp, "wl-test"
server = socket.socket(socket.AF_UNIX)
server.bind(os.path.join(tmp, "wl-test"))
server.listen()
lines = []
h["emit"] = lambda *f: lines.append(f)
arrow = ("cursor", 5, 1, 24, "arrow.png")
threading.Thread(target=h["watch_shapes"], args=(theme, arrow), daemon=True).start()
c, _ = server.accept()
c.settimeout(5)


def ev(obj, op, args=b""):
    c.sendall(struct.pack("<II", obj, (8 + len(args)) << 16 | op) + args)


def wl_string(t):
    b = t.encode() + b"\0"
    return struct.pack("<I", len(b)) + b + b"\0" * (-len(b) % 4)


# ids the helper hands out in order: registry 2, sync 3, seat 4, sources 5, capture 6,
# pointer 7, then per output: wl_output 8, source 9, cursor session 10, capture session 11
for n, iface in enumerate(("wl_seat", "ext_output_image_capture_source_manager_v1",
                           "ext_image_copy_capture_manager_v1", "wl_output")):
    ev(2, 0, struct.pack("<I", n) + wl_string(iface) + struct.pack("<I", 4))
ev(3, 0, struct.pack("<I", 0))
got = b""
while not any(struct.unpack_from("<I", got, i)[0] == 11 for i in range(0, len(got) - 3, 4)):
    got += c.recv(4096)  # wait for the capture session request, whose new id is 11
ev(10, 0)                                  # enter
ev(10, 3, struct.pack("<ii", 12, 12))      # hotspot
ev(11, 0, struct.pack("<II", 24, 24))      # buffer_size
ev(11, 4)                                  # done


def wait_lines(n):  # the helper shows only the last hotspot of a batch, so wait between them
    for _ in range(500):
        if len(lines) >= n:
            return
        threading.Event().wait(0.01)


wait_lines(1)
ev(10, 3, struct.pack("<ii", 3, 3))        # a hotspot no theme cursor has
ev(11, 4)
wait_lines(2)
assert lines[0][:4] == ("cursor", 12, 12, 24) and lines[0][4].endswith("/shape-24-12-12.png"), lines
assert lines[1] == arrow, lines
c.close()
print("ok")
