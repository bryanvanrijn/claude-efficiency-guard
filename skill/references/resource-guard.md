# Resource Guard adapter contract

Enable only trusted local adapters explicitly. Public defaults are disabled, with no Docker requirement. The core loads `resource_providers.<name>` only for configured module names. Optional dependencies belong in the adapter; keep core scheduling independent of Docker or a particular build tool.

Adapter API:

```python
from resources import Request, ResourceBusy

def matches(command):
    return command.startswith("example-build ")

def plan(command, cwd, options, runner):
    # Inspect only; do not launch or mutate the workload here.
    return Request(build_slots=1, memory_bytes=2 * 2**30,
                   label="example build")
```

`runner(argv, cwd)` is a bounded read-only inspection helper. Do not log full configuration output: it may contain secrets. `Request` can also declare startup_slots and a provider `pool` identity with memory_ceiling/memory_committed and cpu_request/cpu_ceiling/cpu_committed. Shared active reservations are checked atomically against these ceilings. Validate provider options and refuse unknown budgets rather than inventing measurements.

Use direct foreground tool invocations for managed operations. Shell chains, substitutions, hidden background jobs and unsupported command forms must not be used to circumvent a denial. The default Docker adapter is conservative: it inspects the active engine and all running-container limits, and requires explicit CPU/memory limits for new workloads. It supports bounded run and Compose v2 configurations; it does not install Compose or edit project/container settings automatically. Unsupported commands require an adapter extension, not a bypass.

Wait for meaningful capacity changes, or arrange approved limits/capacity. Never drop QA work, lower its model capability or replace independent review to fit a resource budget. Never automatically stop, resize or delete existing containers, processes, volumes or networks.

Tool completion or ordinary failure releases the matching lease. If the operation is interrupted or still running in background, retain the lease until its actual work is confirmed idle. The status command exposes lease IDs; manual release requires `--confirmed-idle` and must not be automated from lease age alone. There is no global queue daemon, automatic process termination or time-based lease eviction.

The core samples Windows/Linux host resources; unsupported hosts need a sampler implementation. This is cooperative admission control across projects sharing one installation, not protection against arbitrary manual commands, scripts, aliases, another installation or a job growing beyond its initial reservation. Use hard engine/container limits too. Do not claim that a brief CPU sample or a build reservation prevents every out-of-memory event.

References:

- https://docs.docker.com/engine/containers/resource_constraints/
- https://docs.docker.com/reference/compose-file/container-spec/
