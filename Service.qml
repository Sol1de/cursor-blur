pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Effects
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import "Trail.js" as Trail

// Motion blur for the cursor: copies of its image smeared along the path it
// took over the last few milliseconds, blurred as one. The real cursor is Hyprland's, so this only draws behind it.
Item {
  id: root

  // Injected by omarchy-shell.
  property var shell: null

  readonly property int samples: 28
  readonly property int shutterMs: 55    // how much of the recent path the smear covers
  readonly property real maxLength: 120  // px, so a flick never leaves a long ghost
  readonly property real strength: 0.65
  readonly property int maxCursorSize: 256

  property string cursorSource: ""
  property int hotX: 0
  property int hotY: 0
  property int cursorSize: 24

  property real cx: 0
  property real cy: 0
  property var hist: []                  // recent pointer positions, oldest first
  property var sx: []
  property var sy: []
  property real length: 0
  property bool active: false
  readonly property bool enabledEffect: cursorSource !== "" && !Style.reduceMotion

  function pointerAt(x, y) {
    if (isNaN(x) || isNaN(y)) return
    var now = Date.now()
    var keep = hist.filter(function(p) { return p.t > now - 4 * root.shutterMs })
    keep.push({ x: x, y: y, t: now })
    hist = keep
    if (keep.length > 1) active = true
    cx = x
    cy = y
  }

  function step() {
    var r = Trail.samples(hist, Date.now(), shutterMs, maxLength, samples)
    sx = r.xs
    sy = r.ys
    length = r.length
    if (r.length < 0.5) active = false
  }

  function onScreen(s) {
    return cx >= s.x && cx < s.x + s.width && cy >= s.y && cy < s.y + s.height
  }

  // Sends the cursor image at start and on each shape change, then the pointer position whenever it moves.
  Process {
    running: !Style.reduceMotion  // no polling while the effect is off
    command: ["python3", Qt.resolvedUrl("helper.py").toString().replace("file://", "")]
    stdout: SplitParser {
      onRead: function(line) {
        var f = String(line).trim().split(" ")
        if (f[0] === "pos" && f.length === 3) {
          root.pointerAt(parseFloat(f[1]), parseFloat(f[2]))
        } else if (f[0] === "cursor" && f.length >= 5) {
          var hx = parseInt(f[1]), hy = parseInt(f[2]), sz = parseInt(f[3])
          // same caps as helper.py: never size a texture from unchecked numbers
          if (!(sz > 0 && sz <= root.maxCursorSize && hx >= 0 && hx <= sz && hy >= 0 && hy <= sz)) {
            console.warn("cursor-blur: rejected cursor", line)
            return
          }
          root.hotX = hx
          root.hotY = hy
          root.cursorSize = sz
          root.cursorSource = "file://" + f.slice(4).join(" ")  // the path may hold spaces
        }
      }
    }
    stderr: SplitParser { onRead: function(line) { console.warn("cursor-blur:", line) } }
  }

  // The service has no window of its own to drive a FrameAnimation.
  Timer {
    running: root.enabledEffect && root.active
    repeat: true
    interval: 8
    onTriggered: root.step()
  }

  Variants {
    model: Quickshell.screens

    PanelWindow {
      id: win
      required property var modelData
      screen: modelData

      // Mapped only while the trail is out on this screen, so it never sits
      // over a fullscreen game while the mouse rests.
      visible: root.enabledEffect && root.active && root.onScreen(modelData)
      color: "transparent"
      surfaceFormat.opaque: false
      exclusionMode: ExclusionMode.Ignore
      WlrLayershell.namespace: "cursor-blur"
      WlrLayershell.layer: WlrLayer.Overlay
      WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
      mask: Region {}
      anchors { top: true; bottom: true; left: true; right: true }

      // The smear's bounding box, padded for the blur: blurring one small
      // layer is far cheaper than blurring each copy or the whole screen.
      Item {
        id: smear
        readonly property int pad: 24
        readonly property real minX: root.sx.length ? Math.min.apply(null, root.sx) : root.cx
        readonly property real minY: root.sy.length ? Math.min.apply(null, root.sy) : root.cy
        x: minX - root.hotX - pad - win.modelData.x
        y: minY - root.hotY - pad - win.modelData.y
        width: (root.sx.length ? Math.max.apply(null, root.sx) - minX : 0) + root.cursorSize + 2 * pad
        height: (root.sy.length ? Math.max.apply(null, root.sy) - minY : 0) + root.cursorSize + 2 * pad
        // Slow drifts barely smear; only real motion shows.
        opacity: root.strength * Math.min(1, root.length / 25)
        visible: opacity > 0.01

        layer.enabled: true
        layer.effect: MultiEffect {
          blurEnabled: true
          blur: 0.7
          blurMax: 20
        }

        Repeater {
          model: root.samples

          Image {
            required property int index
            // 0 under the cursor, 1 at the tail, fading out along it.
            readonly property real t: index / root.samples

            source: root.cursorSource
            width: root.cursorSize
            height: root.cursorSize
            sourceSize.width: root.cursorSize   // decode at most cursorSize², whatever the file claims
            sourceSize.height: root.cursorSize
            x: (root.sx[index] || 0) - root.hotX - smear.x - win.modelData.x
            y: (root.sy[index] || 0) - root.hotY - smear.y - win.modelData.y
            opacity: 0.35 * (1 - t) * (1 - t)
            smooth: true
          }
        }
      }
    }
  }
}
