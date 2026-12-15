// Self-check for Trail.js: node test-trail.js
const fs = require("fs"), assert = require("assert")
const m = { exports: {} }
new Function("module", fs.readFileSync(__dirname + "/Trail.js", "utf8").replace(".pragma library", ""))(m)
const { samples } = m.exports

// Circle of radius 100, 4 ms per step: every sample must sit on the circle.
const hist = []
for (let i = 0; i <= 50; i++) { const a = i * 0.02; hist.push({ x: 100 * Math.cos(a), y: 100 * Math.sin(a), t: i * 4 }) }
let r = samples(hist, 200, 55, 120, 28)
assert.strictEqual(r.xs.length, 28)
for (let k = 0; k < 28; k++) assert(Math.abs(Math.hypot(r.xs[k], r.ys[k]) - 100) < 0.5, "off the curve at " + k)
assert(Math.abs(r.xs[0] - hist[50].x) < 1e-9, "first sample is the cursor")
assert(Math.abs(r.length - 100 * 0.02 * 55 / 4) < 0.5, "length = 55 ms of arc: " + r.length)

// Fast straight flick: capped at maxLength.
r = samples([{ x: 0, y: 0, t: 0 }, { x: 1000, y: 0, t: 50 }], 50, 55, 120, 28)
assert(Math.abs(r.length - 120) < 1e-9)

// Pointer resting for longer than the shutter: no trail.
r = samples([{ x: 0, y: 0, t: 0 }, { x: 50, y: 0, t: 10 }], 200, 55, 120, 28)
assert.strictEqual(r.length, 0)
// Single point.
assert.strictEqual(samples([{ x: 5, y: 5, t: 0 }], 10, 55, 120, 4).length, 0)
console.log("ok")
