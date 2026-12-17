# Stage 2 user screenshot inputs

This file documents the screenshot input layout and parser contract only. Source priority, when screenshots may be used, and reporting behavior are governed exclusively by `production/WORK_RULE.md`.

For a report date, store original screenshot files under:

`production/input/screenshots/YYYY-MM-DD/`

Store the matching sidecar at:

`production/input/market-screenshot-observations-YYYY-MM-DD.json`

The sidecar follows `market-screenshot-observations.schema.json`. Each observation identifies one fixture row by group/name and the exact source URL; each captured field records its visible label, value, original image path and capture time. The parser recomputes SHA-256 and rejects missing/out-of-repository images, mismatched dates, wrong URLs, unsupported field labels or duplicate item identities.

Keep each sidecar paired with its source images. Do not reuse screenshots from another report/trading date. A ChatGPT conversation attachment is not automatically available to GitHub Actions; the original image and sidecar must be present in this input path on the branch used by the scheduled runner.
