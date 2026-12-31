# Build a tiny evaluation set for a code-review agent

> Use a few known code changes and expected findings to test whether an agent is useful, consistent and safe to trust.

The goal is not to prove that an agent is intelligent. The goal is to measure whether it catches important issues without overwhelming reviewers with noise.

## The 20-minute experiment

1. Choose three small historical changes that you are allowed to use locally.
2. Write down the expected findings before running the agent.
3. Run the same review instructions on each change.
4. Classify findings as valid, missed, duplicate or false positive.
5. Record severity and whether a human reviewer agrees.

## What to measure

- **Recall:** how many expected issues were found?
- **Precision:** how many reported issues were valid?
- **Severity:** did it catch the consequential problems?
- **Consistency:** does a repeat run produce materially similar findings?

## My Engineering Takeaway

Keep a small, versioned benchmark and rerun it whenever prompts, models, tools or repository context change.
