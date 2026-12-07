# Isolated delivered test suites

The trusted offline Docker guard now executes declared local unittest suites in fresh Python interpreters. The supported top-level import plus TestLoader.loadTestsFromModule declaration uses a lazy module in QA, preventing import-time environment mutations. Real suite imports and execution occur in the child, with separate database bindings, exit status and test logs. Empty or failing suites remain failures. Directly mixing delivered TestCase objects into QA and custom dynamic/package loaders are outside this coverage claim.

Scoped rules cover Flask g, SQLite Error and local Thread/Barrier concurrency. Import-path updates remain restricted to immutable snapshot or trusted interpreter directories. The approval UI reports the actual guarded-policy findings. Pytest-style entries are collected by the trusted runner with plugin auto-loading and workspace cache disabled, temporary logs, and nonzero outcomes for no collection. Arbitrary environment, process, network and filesystem access remain restricted.

The original failed snapshot passes without business-source edits or approvals. Fresh real DeepSeek Task1 and the final same-group Task2 retry both passed with zero approvals. External browsers passed 12 booking/cancellation steps and 18 date/statistics/chart steps. Earlier Task2 framework/import-path and JSON-format failures remain recorded separately: this is not an uninterrupted first-attempt success or evidence of a 100% stable success rate.

Evidence: docs/evidence/isolated-suite-real-summary.json and isolated-suite-regression-complete.json.
