# Recorded endoflife.date responses

`<product>.json` files in the shape of `https://endoflife.date/api/v1/products/<product>`, recorded
on 21 Dec 2026 and cut down to the cycles the tests use. Tests pin "today" to that date.

endoflife.date wasn't reachable from the build machine, so these were built from the release data in
the [endoflife.date repository](https://github.com/endoflife-date/endoflife.date/tree/master/products),
which the API serves. To refresh one: `curl -sS https://endoflife.date/api/v1/products/python`.
