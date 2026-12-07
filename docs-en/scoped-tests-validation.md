# Scoped tests and independent validation

Routine test entries can use SQLite and Flask in the existing read-only, offline Docker guard. SQLite connections must target :memory: or private /tmp paths; URI connections and extension loading are rejected. Environment access requires literal DATABASE, DATABASE_PATH, TESTING or application *_DB keys, and database values must remain in private temporary storage. Dynamic keys, interpreter settings and dangerous actions still require review. Installed package directories are added without executing site hooks or .pth files.

Graph reports, CLI run output and the execution summary distinguish workflow status from artifact validation. Missing independent evidence is UNVERIFIED. Passing configured checks only establishes their stated scope; model-authored browser plans are not an external answer key.

Fixed CLI profiles add Unicode and numeric boundary cases with versioned case counts. Browser checks add input-value and local-path assertions, alongside chart-change and exact-text checks. Real offline Docker and Chromium positive/negative controls cover private SQLite, Flask clients, forbidden paths and a chart that fails to update.

Full regression evidence: docs/evidence/scoped-tests-validation-regression.json. This change does not claim a complete new live DeepSeek Mid_Test rerun or universal acceptance coverage.
