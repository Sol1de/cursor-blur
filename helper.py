#!/usr/bin/env python3
"""Cursor Blur helper.

Prints once 'cursor <png> <xhot> <yhot> <size>' (the xcursor theme's arrow as a PNG),
then 'pos <x> <y>' each time the pointer moves, polling Hyprland's socket.
"""
import os, socket, struct, sys, time, zlib

theme = os.environ.get("XCURSOR_THEME") or "default"
size = int(os.environ.get("XCURSOR_SIZE") or 24)
home = os.path.expanduser("~")
# shortcut: ignores the theme's Inherits= chain, fine for full themes like Bibata
dirs = [f"{home}/.local/share/icons", f"{home}/.icons", "/usr/share/icons"]
src = next((p for d in dirs for p in [f"{d}/{theme}/cursors/left_ptr"] if os.path.isfile(p)), None)
if not src:
    sys.exit(f"cursor-blur: no left_ptr in theme {theme}")

data = open(src, "rb").read()
if data[:4] != b"Xcur":
    sys.exit("cursor-blur: not an xcursor file")
images = []
for i in range(struct.unpack_from("<I", data, 12)[0]):
    kind, _, pos = struct.unpack_from("<III", data, 16 + i * 12)
    if kind == 0xFFFD0002:
        w, h, xhot, yhot = struct.unpack_from("<IIII", data, pos + 16)
        images.append((abs(w - size), w, h, xhot, yhot, pos + 36))
if not images:
    sys.exit("cursor-blur: no image in cursor file")
_, w, h, xhot, yhot, off = min(images)  # nearest size, first frame

rows = bytearray()
for y in range(h):
    rows.append(0)
    for x in range(w):
        b, g, r, a = data[off + (y * w + x) * 4: off + (y * w + x) * 4 + 4]
        un = (lambda c: min(255, c * 255 // a)) if a else (lambda c: 0)  # xcursor is premultiplied
        rows += bytes((un(r), un(g), un(b), a))

def chunk(tag, body):
    return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

out_dir = os.path.join(os.environ.get("XDG_CACHE_HOME") or f"{home}/.cache", "slain.cursor-blur")
os.makedirs(out_dir, exist_ok=True)
out = os.path.join(out_dir, f"{theme}-{w}.png")
with open(out, "wb") as f:
    f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))
print("cursor", out, xhot, yhot, w, flush=True)

sock_path = f"{os.environ['XDG_RUNTIME_DIR']}/hypr/{os.environ['HYPRLAND_INSTANCE_SIGNATURE']}/.socket.sock"
last, still_since = None, 0.0
while True:
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(sock_path)
            s.sendall(b"cursorpos")
            reply = s.recv(64).decode()
    except OSError:
        time.sleep(1)
        continue
    now = time.monotonic()
    if reply != last:
        last, still_since = reply, now
        x, _, y = reply.partition(",")
        print("pos", x.strip(), y.strip(), flush=True)
    # ~250 Hz while moving (less lag between cursor and smear), 10 Hz once the pointer has rested a moment
    time.sleep(0.004 if now - still_since < 0.5 else 0.1)
