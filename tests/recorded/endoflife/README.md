# Recorded endoflife.date responses

`<product>.json` files in the shape of `https://endoflife.date/api/<product>.json`, recorded on
21 Dec 2026 and cut down to the cycles the tests use. Tests pin "today" to that date (see `tests/test_eol.py`), so the statuses they
expect stay true as real dates pass.

These were built from the release data in the
[endoflife.date repository](https://github.com/endoflife-date/endoflife.date/tree/master/products)
(the same data the API serves) because endoflife.date itself wasn't reachable when they were
recorded. To refresh them from the live API:

```sh
for p in python django nodejs wagtail; do
  curl -sS "https://endoflife.date/api/$p.json" -o "tests/recorded/endoflife/$p.json"
done
```

Then update `TODAY` in `tests/test_eol.py` to the recording date and fix any expectations
whose dates have moved.
