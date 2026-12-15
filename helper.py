#!/usr/bin/env python3
"""Cursor Blur helper.

Prints 'cursor <xhot> <yhot> <size> <png>' (path last: it may hold spaces) with the cursor image: the xcursor theme's arrow at
start, then the theme image of the current shape (text beam, hand, resize...) each time it changes.
Hyprland shares the cursor's hotspot and size, not its name or image, so the shape is the theme
cursor with that hotspot. Prints 'pos <x> <y>' each time the pointer moves, polling Hyprland's socket.
"""
import itertools, json, os, re, socket, stat, struct, sys, tempfile, threading, time, zlib

MAX_FILE = 16 << 20  # most cursor files are a few hundred KiB, animated busy cursors ~9 MiB
MAX_DIM = 256       # px; cursors top out around 96-128
MAX_REPLY = 1 << 20  # Hyprland's replies here are a few KiB
# the only files the helper writes, so the only ones it deletes
OWN_FILE = re.compile(r"(arrow-\d+|shape-\d+-\d+-\d+)\.png|cursor-blur-\w+\.tmp")
# Several cursors can share a hotspot (text beam, cross, move...): these names win, the rest go alphabetically.
PREFERRED = ("left_ptr", "default", "xterm", "text", "pointer", "hand2")

home = os.path.expanduser("~")
out_dir = os.path.join(os.environ.get("XDG_CACHE_HOME") or f"{home}/.cache", "cursor-blur")
hypr_sock = f"{os.environ['XDG_RUNTIME_DIR']}/hypr/{os.environ['HYPRLAND_INSTANCE_SIGNATURE']}/.socket.sock"
print_lock = threading.Lock()


def emit(*fields):
    with print_lock:
        print(*fields, flush=True)


def warn(msg):
    print(f"cursor-blur: {msg}", file=sys.stderr, flush=True)


def write_png(name, bgra, w, h):
    """Writes premultiplied BGRA pixels (the xcursor layout) as a PNG in the cache; returns its path."""
    rows = bytearray()
    for y in range(h):
        rows.append(0)
        for x in range(w):
            b, g, r, a = bgra[(y * w + x) * 4: (y * w + x) * 4 + 4]
            un = (lambda c: min(255, c * 255 // a)) if a else (lambda c: 0)
            rows += bytes((un(r), un(g), un(b), a))

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    out = os.path.join(out_dir, name)
    # write to an exclusively created temp file, then rename over: a symlink at `out` is replaced, never followed
    fd, tmp = tempfile.mkstemp(dir=out_dir, prefix="cursor-blur-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                    + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))
        os.replace(tmp, out)
    except BaseException:
        os.unlink(tmp)
        raise
    return out


def hypr(cmd):
    deadline = time.monotonic() + 0.5  # a stalled or endless compositor must not freeze polling
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(0.5)
        s.connect(hypr_sock)
        s.sendall(cmd)
        reply = b""
        while chunk := s.recv(65536):
            reply += chunk
            left = deadline - time.monotonic()
            if len(reply) > MAX_REPLY or left <= 0:
                raise TimeoutError("Hyprland reply too long or too slow")
            s.settimeout(left)
    return reply.decode()


def xcursor_images(path):
    """(data, [(w, h, xhot, yhot, offset), ...]) for each checked image of an xcursor file, or None."""
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_FILE + 1)
    except OSError:
        return None
    if len(data) > MAX_FILE or len(data) < 16 or data[:4] != b"Xcur":
        return None
    ntoc = struct.unpack_from("<I", data, 12)[0]
    if 16 + ntoc * 12 > len(data):
        return None
    images = []
    for i in range(ntoc):
        kind, _, pos = struct.unpack_from("<III", data, 16 + i * 12)
        if kind != 0xFFFD0002 or pos + 36 > len(data):
            continue
        w, h, xhot, yhot = struct.unpack_from("<IIII", data, pos + 16)
        if 0 < w <= MAX_DIM and 0 < h <= MAX_DIM and xhot <= w and yhot <= h \
                and pos + 36 + w * h * 4 <= len(data):
            images.append((w, h, xhot, yhot, pos + 36))
    return data, images


def theme_cursors():
    """The xcursor theme's cursors directory, or None."""
    theme = os.environ.get("XCURSOR_THEME") or "default"
    # the theme name becomes a path component, so keep it to one plain directory name
    if not re.fullmatch(r"[A-Za-z0-9_+-][A-Za-z0-9._+ -]*", theme):
        return warn(f"refusing theme name {theme!r}")
    # shortcut: ignores the theme's Inherits= chain, fine for full themes like Bibata
    dirs = [f"{home}/.local/share/icons", f"{home}/.icons", "/usr/share/icons"]
    found = next((f"{d}/{theme}/cursors" for d in dirs if os.path.isfile(f"{d}/{theme}/cursors/left_ptr")), None)
    if not found:
        warn(f"no left_ptr in theme {theme}")
    return found


def theme_arrow(cursors):
    """Prints the arrow, shown until the first shape change; returns its 'cursor' line fields."""
    try:
        size = int(os.environ.get("XCURSOR_SIZE") or 24)
    except ValueError:
        size = 24
    data, images = xcursor_images(f"{cursors}/left_ptr") or (None, [])
    if not images:
        return warn("no usable image in left_ptr")
    w, h, xhot, yhot, off = min(images, key=lambda i: abs(i[0] - size))  # nearest size, first frame
    try:
        line = ("cursor", xhot, yhot, w, write_png(f"arrow-{w}.png", data[off:off + w * h * 4], w, h))
    except OSError as e:  # a full or read-only cache: no trail, but the helper lives on
        return warn(f"cannot write the arrow: {e}")
    emit(*line)
    return line


def prepare_cache():
    """Makes sure the cache is our own real directory, then clears what an earlier run left; False if it isn't."""
    os.makedirs(out_dir, mode=0o700, exist_ok=True)
    st = os.lstat(out_dir)  # lstat: a link to another directory is refused, not followed
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        warn(f"refusing cache {out_dir}: not a directory of our own")
        return False
    os.chmod(out_dir, 0o700)
    for f in os.listdir(out_dir):
        path = os.path.join(out_dir, f)
        try:
            if OWN_FILE.fullmatch(f) and stat.S_ISREG(os.lstat(path).st_mode):  # .tmp: left by a helper killed mid-write
                os.unlink(path)
        except FileNotFoundError:  # a dying helper renamed it meanwhile
            pass
    return True


def shape_index(cursors):
    """{(size, xhot, yhot): (path, offset, height)}: the first frame of each theme cursor, preferred names first."""
    names = sorted(os.listdir(cursors), key=lambda n: (PREFERRED.index(n) if n in PREFERRED else len(PREFERRED), n))
    index = {}
    for path in dict.fromkeys(os.path.realpath(f"{cursors}/{n}") for n in names):  # aliases are symlinks
        _, images = xcursor_images(path) or (None, [])
        for w, h, xhot, yhot, off in images:
            index.setdefault((w, xhot, yhot), (path, off, h))
    return index


def watch_shapes(cursors, arrow):
    """Follows the cursor's hotspot and size through one ext-image-copy-capture cursor session per output."""
    index = shape_index(cursors)
    wl = socket.socket(socket.AF_UNIX)
    wl.connect(os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ.get("WAYLAND_DISPLAY") or "wayland-0"))  # may be absolute
    ids = itertools.count(2)  # 1 is wl_display
    on = {}                   # object id -> event handler(opcode, args)

    def req(obj, op, args=b""):
        wl.sendall(struct.pack("<II", obj, (8 + len(args)) << 16 | op) + args)

    def new(handler=lambda op, a: None):
        i = next(ids)
        on[i] = handler
        return i

    def string(a, at):  # returns (text, offset after it)
        n = struct.unpack_from("<I", a, at)[0]
        return a[at + 4:at + 3 + n].decode(), at + 4 + n + (-n % 4)

    def display_event(op, a):
        if op == 0:
            raise RuntimeError(f"wayland error: {string(a, 8)[0]}")

    globals_, outputs, started = {}, [], [False]

    def registry_event(op, a):
        if op != 0:
            return
        name = struct.unpack_from("<I", a)[0]
        iface, at = string(a, 4)
        if iface == "wl_output":
            outputs.append((name, struct.unpack_from("<I", a, at)[0]))
            if started[0]:  # hotplugged
                watch_output(*outputs[-1])
        else:
            globals_[iface] = name

    def bind(iface, version, name=None, handler=lambda op, a: None):
        i = new(handler)
        req(registry, 0, struct.pack("<II", globals_[iface] if name is None else name, len(iface) + 1)
            + iface.encode() + b"\0" * (4 - len(iface) % 4)  # NUL, then padding to 4 bytes
            + struct.pack("<II", version, i))
        return i

    buf, dirty = b"", set()

    def pump():
        nonlocal buf
        data = wl.recv(65536)
        if not data:
            raise RuntimeError("compositor closed the connection")
        buf += data
        while len(buf) >= 8:
            obj, word = struct.unpack_from("<II", buf)
            size = word >> 16
            if size < 8 or len(buf) < size:
                break
            body, buf = buf[8:size], buf[size:]
            on.get(obj, lambda op, a: None)(word & 0xFFFF, body)
        # after the whole batch: entering an output comes with its hotspot, so show both at once
        while dirty:
            dirty.pop()()

    on[1] = display_event
    registry = new(registry_event)
    req(1, 1, struct.pack("<I", registry))
    synced = []
    req(1, 0, struct.pack("<I", new(lambda op, a: synced.append(1))))
    while not synced:
        pump()
    need = ("wl_seat", "ext_output_image_capture_source_manager_v1", "ext_image_copy_capture_manager_v1")
    if not all(k in globals_ for k in need):
        return warn("the compositor doesn't share the cursor shape; the trail keeps the arrow")
    seat = bind("wl_seat", 1)
    sources = bind("ext_output_image_capture_source_manager_v1", 1)
    capture = bind("ext_image_copy_capture_manager_v1", 1)
    pointer = new()
    req(seat, 0, struct.pack("<I", pointer))
    last = [None]  # the shape printed last
    pngs = {}      # (size, xhot, yhot) -> PNG already written

    def watch_output(name, version):
        o = {"in": False, "hot": None, "size": None, "scale": 1.0}

        def show():
            if not (o["in"] and o["hot"] and o["size"] is not None):
                return
            (hx, hy), w, s = o["hot"], o["size"], o["scale"]
            if (w, hx, hy, s) == last[0]:
                return
            last[0] = (w, hx, hy, s)
            # shortcut: assumes the hotspot is in buffer pixels, like the size; checked at scale 1 only
            found = index.get((w, hx, hy))
            if not found:
                return emit(*arrow) if arrow else None  # a shape the theme doesn't have, e.g. an app's own image
            if (w, hx, hy) not in pngs:
                path, off, h = found
                data, _ = xcursor_images(path) or (None, None)
                if not (data and off + w * h * 4 <= len(data)):
                    return
                try:
                    pngs[w, hx, hy] = write_png(f"shape-{w}-{hx}-{hy}.png", data[off:off + w * h * 4], w, h)
                except OSError as e:  # skip this shape, keep tracking
                    return warn(f"cannot write a cursor shape: {e}")
            emit("cursor", round(hx / s), round(hy / s), round(w / s), pngs[w, hx, hy])

        def output_event(op, a):
            if op == 4:  # name; the scale comes from Hyprland, wl_output only knows whole numbers
                out_name = string(a, 0)[0]
                try:
                    o["scale"] = next(m["scale"] for m in json.loads(hypr(b"j/monitors")) if m["name"] == out_name) or 1.0
                except (OSError, ValueError, StopIteration):
                    pass

        def cursor_event(op, a):
            if op in (0, 1):  # enter, leave
                o["in"] = op == 0
            elif op == 3:     # hotspot
                o["hot"] = struct.unpack("<ii", a)
            dirty.add(show)

        def session_event(op, a):
            if op == 0:  # buffer_size: the cursor image's size
                w, h = struct.unpack("<II", a)
                o["size"] = w if 0 < w <= MAX_DIM and w == h else 0  # 0: no theme cursor, so the arrow
            elif op == 4:
                dirty.add(show)

        output = bind("wl_output", min(version, 4), name, output_event)
        source = new()
        req(sources, 0, struct.pack("<II", source, output))
        cursor = new(cursor_event)
        req(capture, 1, struct.pack("<III", cursor, source, pointer))
        req(cursor, 1, struct.pack("<I", new(session_event)))  # only for buffer_size; no frame is ever captured

    for out in outputs:
        watch_output(*out)
    started[0] = True
    while True:
        pump()


def shapes(cursors, arrow):
    try:
        watch_shapes(cursors, arrow)
    except Exception as e:  # the arrow stays; position polling must go on
        warn(f"cursor shape tracking off: {e}")
        if arrow:  # don't leave the trail stuck on the last shape
            emit(*arrow)


if __name__ == "__main__":
    if not prepare_cache():
        sys.exit(1)
    cursors = theme_cursors()
    if cursors:
        threading.Thread(target=shapes, args=(cursors, theme_arrow(cursors)), daemon=True).start()

    last, still_since = None, 0.0
    while True:
        try:
            reply = hypr(b"cursorpos")
        except (OSError, UnicodeDecodeError):
            time.sleep(1)
            continue
        now = time.monotonic()
        if reply != last:
            last, still_since = reply, now
            x, _, y = reply.partition(",")
            emit("pos", x.strip(), y.strip())
        # ~250 Hz while moving (less lag between cursor and smear), 10 Hz once the pointer has rested a moment
        time.sleep(0.004 if now - still_since < 0.5 else 0.1)
