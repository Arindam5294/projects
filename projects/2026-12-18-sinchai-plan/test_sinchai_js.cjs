// Parity tests for the browser core: node test_sinchai_js.cjs
const assert = require("assert"), S = require("./sinchai.js");
const near = (a, b, tol, m) => assert.ok(Math.abs(a - b) <= tol, `${m}: ${a} vs ${b}`);
near(S.satVp(25), 3.168, 0.002, "e°(25)");
near(S.ra(-20, 246)[0], 32.2, 0.15, "Ra example 8");
near(S.et0({ tmax: 21.5, tmin: 12.3, rhmax: 84, rhmin: 63, u2: S.u2FromUz(10 / 3.6), lat: 50.8, doy: 187, elev: 100, sun: 9.25 }), 3.9, 0.1, "ET0 example 18");
const wheat = S.CROPS.find(c => c.name === "wheat");
const rows = S.schedule({ crop: wheat, sown: "2026-11-20", start: "2026-11-20", et0s: Array(120).fill(3.5), method: "sprinkler", pumpLps: 4 });
const irr = rows.filter(r => r.irrigate);
assert.deepStrictEqual(irr.map(r => r.date), ["2026-12-11", "2027-01-01", "2027-01-22", "2027-02-12", "2027-03-05"], "same dates as sinchai.py");
near(irr.reduce((a, r) => a + r.gross, 0), 441.0, 0.6, "season gross mm matches python");
console.log("JS core: all parity tests passed");
