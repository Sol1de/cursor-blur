# Cursor Blur

An [Omarchy](https://omarchy.org) shell plugin that gives the mouse cursor a soft motion blur: while it moves, a short blurred smear of the cursor follows the path it just took, then fades as soon as it stops. No settings.

## Requirements

- Omarchy 4.5+ on Hyprland
- `python3` (standard library only), already on every Omarchy install
- An xcursor theme set in `$XCURSOR_THEME` (Omarchy's default works)

## Install

```bash
omarchy plugin add https://github.com/Sol1de/cursor-blur --enable
```

## Remove

```bash
omarchy plugin remove io.github.sol1de.cursor-blur
rm -rf ~/.cache/cursor-blur
```

The plugin writes nothing else: no config, no system files.

## How it works

- Hyprland draws the real cursor, so the plugin draws behind it: copies of the current cursor shape from your xcursor theme (arrow, text beam, hand, resize...), spread along the last ~55 ms of movement (120 px at most) and blurred as one layer.
- `helper.py` reads the pointer position from Hyprland's socket (~250 Hz while moving, 10 Hz at rest). It follows the cursor's hotspot through Wayland's `ext-image-copy-capture` cursor session (no screen capture: no frame is ever requested) and picks the `$XCURSOR_THEME` cursor with that hotspot, written as a PNG in `~/.cache/cursor-blur/`.
- The overlay is mapped only while the smear is out, and only on the screen under the cursor.
- It turns itself off with `omarchy toggle animations`.

Tune `shutterMs` (length), `maxLength` and `strength` at the top of `Service.qml`, then run `omarchy-restart-shell`.

## Limits

- Hyprland shares the cursor's hotspot, not its name, so shapes with the same hotspot look alike to the plugin: the text beam, the cross, the move cursor and (with Bibata) the busy cursor all show as the text beam.
- A cursor image drawn by an app itself, or missing from the theme, shows as the arrow.
- Themes that rely on `Inherits=` for the arrow aren't followed.

## Test

The trail path math, the helper's file checks and its shape tracking (against a fake compositor) have self-checks:

```bash
node test-trail.js
python3 test-helper.py
```

## License

MIT
