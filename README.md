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

- Hyprland draws the real cursor, so the plugin draws behind it: copies of your xcursor theme's arrow, spread along the last ~55 ms of movement (120 px at most) and blurred as one layer.
- `helper.py` extracts the arrow from `$XCURSOR_THEME` to a PNG in `~/.cache/cursor-blur/`, then reads the pointer position from Hyprland's socket (~250 Hz while moving, 10 Hz at rest).
- The overlay is mapped only while the smear is out, and only on the screen under the cursor.
- It turns itself off with `omarchy toggle animations`.

Tune `shutterMs` (length), `maxLength` and `strength` at the top of `Service.qml`, then run `omarchy-restart-shell`.

## Limits

- The smear always shows the arrow, even when the cursor is a text beam or a hand: Hyprland doesn't expose the current shape.
- Themes that rely on `Inherits=` for the arrow aren't followed.

## Test

The trail path math has a self-check:

```bash
node test-trail.js
```

## License

MIT
