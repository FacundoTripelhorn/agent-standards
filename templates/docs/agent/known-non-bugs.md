# Known non-bugs

Behaviour that looks wrong but is intended. Before "fixing" something on this
list, ask. Each entry: what you see, why it is on purpose, what not to do.

## <Short name of the behaviour>

- **What you see:** <the symptom>
- **Why it is intended:** <the reason, link to the decision if there is one>
- **Do not:** <the tempting wrong fix>

<!-- Keep this entry if CI has a `changes` job (the Unity CI template has
one); delete it otherwise. -->

## A documentation-only pull request skips `test`

- **What you see:** on a pull request that changes only Markdown, the
  `test` job shows as skipped and `check` passes.
- **Why it is intended:** the `changes` job classified the change as
  documentation only, and its step summary says why. Running the tests
  there would prove nothing and costs a full test run (`ci.md`, "CI is
  the source of truth").
- **Do not:** run `test` as a green no-op instead, add a workflow-level
  `paths-ignore`, or skip `test` for any other reason.

## Quick triage

| Observation                          | Likely cause                              | Action                          |
| ------------------------------------ | ----------------------------------------- | ------------------------------- |
| <symptom>                            | <intended behaviour>                      | Expected; <what to do instead>  |
| `test` skipped on a Markdown-only PR | The `changes` job said documentation only | Expected; read its step summary |
