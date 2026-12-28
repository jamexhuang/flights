# v3.9.2 – A refusal without details is recognised

## Fixed

- **Google's short refusal** (`[["wrb.fr",null,null,null,null,[13]]]`) was read as
  "no flights". The shopping RPC sent the same request four times, waited about
  ten seconds in between, and then reported `diagnostics.status == "empty"`. It
  now stops after one request with `status == "rejected"` and `error_code == 13`.
  This concerns every multi-city search, because their page holds no flights and
  the RPC is their only source.
- The short form of error 3 (dates that are not on sale) is "no flights" at once.
- Both short forms are understood on a results page, too.

## Documentation

- `docs/multicity.md` says that Google refuses most multi-city RPC calls, and shows
  how to price such a trip from one-way searches and link to Google's own total.
