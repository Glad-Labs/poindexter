# Modules

**Last Updated:** 2026-12-26

A module is a folder that owns one business function: its tables, API routes,
scheduled jobs and pipeline steps. `content`, which writes and publishes articles, ships with
Poindexter. Glad Labs also runs a private one on the same system.

To build one, follow
[Extending Poindexter, section 9](../operations/extending-poindexter.md#9-add-a-module-a-whole-business-function).

## Where the line is

- **The kernel** (`services/`, `plugins/`) is shared: the pipeline engine, settings, model
  calls and the job scheduler. It should know nothing about any one business.
- **A module** (`modules/<name>/`) holds everything specific to one function.
- **Plugins** are single capabilities that modules use. See
  [Plugins](./plugin-architecture.md).

The kernel reaches the content module only through `modules/content/api.py`.
Three places load it by name instead: the plugin registry, the step finder and
the HTTP client setup. `scripts/ci/kernel_purity_lint.py` stops new
exceptions.

## What a module provides

The interface is `plugins/module.py`. A folder containing `<name>_module.py` is
found when the system starts. One that is present but broken stops the start.

| Part                     | What happens today                                                                                     |
| ------------------------ | ------------------------------------------------------------------------------------------------------ |
| `manifest()`             | Name, version, description, and `public` or `private`. `requires` is recorded but not enforced         |
| `migrate(pool)`          | Runs the module's own migrations after the shared ones, recorded in `module_schema_migrations`         |
| `register_routes(app)`   | Adds its API routes when the worker starts                                                             |
| `register_cli(parser)`   | Adds its `poindexter` commands. The worker calls this too, with `None`, so ignore that                 |
| `jobs/`                  | The jobs listed in `JOBS` join the shared schedule                                                     |
| `atoms/`                 | Its pipeline steps, once the manifest names the folder in `atoms_package`. Every pipeline can use them |
| `register_probes(…)`     | Listed at `GET /api/modules/probes`, but the brain does not run them yet                               |
| `register_dashboards(…)` | Called with `None` and does nothing. Put dashboards in `infrastructure/grafana/dashboards/`            |

**Marking a module `private` does not hide it.** The public copy of the repository is
filtered by a list of paths in `scripts/sync-to-github.sh`, so a private module's
folder must be added there. See
[the visibility design](./2026-06-04-module-visibility-sync-design.md).

## Limits

- Modules share one process. There is no sandbox.
- Adding or changing one needs a restart.
- Modules talk to each other through the database, not by importing each other.
- Nothing orders migrations between modules, so don't depend on another module's tables.

This page replaced the May 2026 design document. The plan and its history are in
[poindexter#490](https://github.com/Glad-Labs/poindexter/issues/490).
