# Task 8: Lost and Found Log

```text
Our student society runs a lost-and-found through chat messages. Item descriptions are inconsistent, and two people sometimes ask for the same item.

Please build a simple lost-and-found log. Use about ten clearly labelled mock items, each with a unique identifier, a category, the date found, a short description, and a status: stored, claim pending, returned, or disposed.

Rules:
1. A member can file a claim on a stored item and see whether the claim is pending, accepted, or rejected.
2. If a second member claims an item that already has a pending claim, the system flags the conflict for the organizer instead of deciding automatically.
3. The organizer can accept or reject a claim; at most one claim per item can be accepted, and accepting it marks the item as returned.
4. The organizer can mark a stored item as disposed; disposed and returned items accept no new claims.

A simple local application is sufficient, and records must remain after the application restarts. It must run without an internet connection, using only the standard library of the chosen language or tools already installed; do not download packages or call external services. Deliver the application, brief instructions for running it, and evidence that each rule works. You can ask me about any rule that is unclear.
```
