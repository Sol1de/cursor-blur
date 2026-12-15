.pragma library

// Places n points evenly along the path the pointer took over the last
// shutterMs, newest first, so a circle leaves a curved smear, not a chord.
// hist: [{x, y, t}] oldest first, its last entry the current position.
function samples(hist, now, shutterMs, maxLength, n) {
  var head = hist[hist.length - 1]
  var pts = [head]
  var cutoff = now - shutterMs
  for (var i = hist.length - 2; i >= 0; i--) {
    var p = hist[i], newer = hist[i + 1]
    if (p.t < cutoff) {
      // The pointer held still from `newer` until now, so the window may end
      // before newer was even reached; otherwise cut the segment at cutoff.
      if (newer.t > cutoff) {
        var f = (newer.t - cutoff) / (newer.t - p.t)
        pts.push({ x: newer.x + (p.x - newer.x) * f, y: newer.y + (p.y - newer.y) * f })
      }
      break
    }
    pts.push(p)
  }

  var cum = [0]
  for (var j = 1; j < pts.length; j++)
    cum.push(cum[j - 1] + Math.hypot(pts[j].x - pts[j - 1].x, pts[j].y - pts[j - 1].y))
  var length = Math.min(cum[cum.length - 1], maxLength)

  var xs = [], ys = [], seg = 1
  for (var k = 0; k < n; k++) {
    var d = length * k / n
    while (seg < pts.length - 1 && cum[seg] < d) seg++
    var span = cum[seg] - cum[seg - 1]
    var g = seg < pts.length && span > 0 ? (d - cum[seg - 1]) / span : 0
    var a = pts[seg - 1], b = pts[Math.min(seg, pts.length - 1)]
    xs.push(a.x + (b.x - a.x) * g)
    ys.push(a.y + (b.y - a.y) * g)
  }
  return { xs: xs, ys: ys, length: length }
}

if (typeof module !== "undefined") module.exports = { samples: samples }
