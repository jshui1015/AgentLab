# Data Quality Audit — Local Test Example

This is a new example, not an instructor test and not a completed real-API evaluation.

## Setup

In a new chat, select Custom roles in Role Initialization and upload role_initialization.json. Import roles and start the chat. Upload energy_records.txt as an ordinary task input. This roster uses new agent IDs and the existing supervisor/coder/verifier execution capabilities.

## Task 1 — Paste into chat

Please audit the attached campus energy records and prepare an English audit_report.md for the operations manager. Identify exact duplicate rows, missing readings, negative readings and conflicting readings for the same record ID. Count exact duplicates only once. Exclude records with missing, negative or conflicting readings from the verified energy totals; list each excluded record and explain why. Show verified totals by site and overall, the record IDs used, and any information needed to resolve the remaining issues. Use only the supplied file. Keep any calculation helper scripts internal; the deliverable should be the readable report.

## Task 2 — Same chat

After Task 1 has completed, upload corrections.txt and send:

Please update the audit using the attached confirmed corrections. Preserve the original source data, show an adjustment table and recalculate the site and overall totals. Deliver updated_audit_report.md and explain what changed compared with the previous verified report. Have the calculations and treatment of duplicates independently checked. Do not use web search.

## Manual acceptance checks

Task 1: one exact duplicate row is removed. E004, E005 and E007 are excluded with reasons. Verified totals: Library 220, Sports Hall 80, Lab 50; overall 350 kWh. Used IDs: E001, E002, E003, E006.

Task 2: E004=70, E005=20, E007=95. Library 315, Sports Hall 150, Lab 70; overall 535 kWh. Difference from the prior verified total is +185 kWh. E002 must still be counted once. Original source rows must remain unchanged.

Inspect actual plan and trace to confirm which configured roles participated. Roster import alone does not prove that every role executed a node. This sample has only passed configuration parsing; no real model run is claimed.
