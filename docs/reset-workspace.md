# Reset the local workspace state

Running `omnix init --force` in an existing workspace rewrites four files in
`.project/` with the initial state for the supplied project name and description.

| File | What gets reset |
| --- | --- |
| `project.blueprint.json` | The project blueprint |
| `project.memory.json` | Project memory |
| `models.json` | Model configuration |
| `tasks.json` | The task plan |

Existing generated artifacts under `.project/artifacts/` and the project identity
in `.project/omnix_project.json`, if present, are preserved.

## Try a backup and restore

With Omnix installed, run these commands in a POSIX shell. They create a
disposable workspace and keep the backup alongside it.

```sh
demo=$(mktemp -d)
mkdir "$demo/workspace"
cd "$demo/workspace"
omnix init --project-name Original
tar -cf "$demo/state.tar" -C .project project.blueprint.json project.memory.json models.json tasks.json

omnix init --force --project-name Reset
tar -xf "$demo/state.tar" -C .project
```

The restored blueprint and memory contain the original project name. Restoring
just the four archived files also leaves the artifacts and project identity in place.
