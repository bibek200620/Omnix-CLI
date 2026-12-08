# Read artifact metadata as JSON

Run `omnix artifacts --json` from an initialized workspace, or pass its path
with `--workspace`. The command writes a JSON array to standard output.

```sh
omnix artifacts --json --workspace .
```

A newly initialized workspace with no artifacts returns `[]`. A workspace with
a generated artifact can return an array like this:

```json
[
  {
    "id": "art_002",
    "title": "API design",
    "task_id": "task_002",
    "agent": "backend",
    "artifact_type": "api_design"
  }
]
```

Each entry contains metadata. Use `omnix artifact art_002` to inspect the full
artifact in this example. If an artifact file is malformed or unreadable, JSON
mode writes an error to standard error and exits with a nonzero status. Check
the exit status before parsing the output in a script.
