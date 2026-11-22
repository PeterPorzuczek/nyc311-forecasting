# Sources verified during implementation

Verification date: November 22, 2026. API documentation and tests of pinned libraries.

- [NYC311 metadata/about](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9/about_data): records from 2020 onward.
- Reading `https://data.cityofnewyork.us/api/views/erm2-nwe9.json` returned the dataset
  name “311 Service Requests from 2020 to Present”, `unique_key=text` and `created_date=calendar_date`.
- Small real API probe: select `unique_key,:updated_at`; where
  `:updated_at >= '2026-01-01T00:00:00Z'`; order `:updated_at,unique_key`; limit 2.
  HTTP 200 returned two text keys and the same fixed timestamp with milliseconds/Z.
  A separate attempt to sort a selected day by updated_at timed out; it was not treated
  as an empty day. The runtime client also probes field availability.
- [Socrata system fields](https://dev.socrata.com/docs/system-fields.html): explicit select,
  fixed timestamps and the caveat about full dataset replacement.
- [SoQL where](https://dev.socrata.com/docs/queries/where.html): AND/OR predicates for keyset pagination.
- [Floating timestamp](https://dev.socrata.com/docs/datatypes/floating_timestamp.html):
  timestamps without offsets, interpreted in the provider's local timezone.
- [MongoDB atomicity](https://www.mongodb.com/docs/manual/core/write-operations-atomicity/):
  document atomicity and expected-value filters for concurrent updates.
- [MongoDB unique indexes](https://www.mongodb.com/docs/manual/core/index-unique/):
  uniqueness independent of a pre-write find operation.
- [PyMongo bulk writes](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/crud/bulk-write/):
  collection bulk_write and error propagation; the API was also exercised with installed
  PyMongo 4.10.1 against MongoDB 8.2.6.
- [CatBoost categorical features](https://catboost.ai/docs/en/features/categorical-features): native categories without manual one-hot encoding.
- [CatBoost Poisson](https://catboost.ai/docs/en/concepts/loss-functions-regression): nonnegative counts.
- [CatBoost predict](https://catboost.ai/docs/en/concepts/python-reference_catboostregressor_predict): Exponent returns the mean and RawFormulaVal its logarithm; verified by a test.
- [CatBoost has_time](https://catboost.ai/docs/en/references/training-parameters/common#has_time): preserves object order during training.
- [CatBoost 1.2.10](https://pypi.org/project/catboost/1.2.10/): pinned version executed on Windows CPython 3.12.
- [Socrata LIMIT](https://dev.socrata.com/docs/queries/limit.html): the default is 1,000 records; an explicit limit and complete pagination are required.
