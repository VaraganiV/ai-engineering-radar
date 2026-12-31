# Context engineering: give the agent the right information

> More context is not automatically better. Learn to select, structure and refresh what an agent needs for a task.

Context engineering is the deliberate design of what an agent sees while solving a task. It includes instructions, task state, retrieved files, tool results and prior decisions.

## A simple flow

1. Start with the task and acceptance criteria.
2. Identify the relevant module, interfaces, tests and architecture notes.
3. Provide concise, authoritative repository guidance.
4. Let the agent inspect additional files when needed instead of dumping the entire repository into the prompt.
5. Check whether the context was sufficient by reviewing the result and missing assumptions.

## Practical trade-off

Too little context causes incorrect assumptions. Too much irrelevant context consumes attention and can obscure the important constraints. Retrieval quality and freshness matter as much as context volume.

## My Engineering Takeaway

For one existing module, write a short module map: purpose, dependencies, invariants, test commands and known risks. Compare agent results with and without it.
