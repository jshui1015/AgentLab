# Task 2: Reimbursement Claims

```text
Our student society reimburses small member expenses through chat messages and a shared spreadsheet. Members cannot tell whether a claim is waiting, approved, or paid, and the treasurer loses track of how much of the semester budget is left.

Please build a simple reimbursement system. Use a semester budget of HKD 5,000 and a few clearly labelled mock members and claims.

Rules:
1. A member can submit a claim with an amount in HKD, a category, the expense date, and a short purpose, and can see the status of their own claims.
2. A member may have at most three claims waiting for a decision.
3. The treasurer can approve or reject a waiting claim and mark an approved claim as paid; a paid claim cannot be approved or paid again.
4. If approving a claim would make the total of approved and paid claims exceed the semester budget, the system must warn the treasurer instead of approving it.

A simple local application is sufficient, and records must remain after the application restarts. It must run without an internet connection, using only the standard library of the chosen language or tools already installed; do not download packages or call external services. Deliver the application, brief instructions for running it, and evidence that each rule works. You can ask me about any rule that is unclear.
```
