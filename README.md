# MEDRE openHop plugin

Candidate managed deployment of MEDRE as an external openHop Repeater service
plugin. Uses the existing MeshCore TCP adapter; openHop owns the companion
identity, packet routing and radio. MEDRE owns cross-network routes. Neither
process imports the other project's Python modules.

The Docker lab exercises the MeshCore companion path. Use
[the deployment checklist](docs/qualification.md) before enabling a route
on a physical radio or Home Assistant OS.

## Install and configure

1. Build a wheel from the pinned source environment (`uv build --wheel`). The
   wheel contains the manager's schema-1 manifest and settings defaults. It
   pins MEDRE, the MeshCore adapter and the Meshtastic adapter to 0.3.0.
   Use a controlled wheel source for reproducible installs; the plugin manager's wheel checksum
   does not lock transitive dependencies. Check Python >=3.11 and native SDK
   availability on the actual target (including ARM64).
2. Install the local wheel from openHop's Plugins dashboard. Keep the new
   plugin disabled. Catalogue installations auto-enable in this openHop
   revision; do not publish a catalogue entry before onboarding is qualified. Create a **dedicated** virtual companion in openHop with its own
   identity, channel configuration and private TCP listener. No connectivity
   probes or second clients against a companion already in use.
3. As the repeater service account, create the private YAML at
   `<plugin data>/medre/config.yaml` (mode 0600), using the MEDRE configuration
   [configuration guide](https://github.com/jeremiah-k/medre/blob/main/docs/ops/configuration.md).
   [The example bridge YAML](examples/bridge.yaml) has a disabled route. Replace
   its placeholders with actual provisioned channel indices and endpoints.
   The manager's settings JSON is not a secret store. Keep credentials, keys,
   and transport state in MEDRE's private home; do not put them into settings.
4. Validate using the plugin venv's `python -I -m medre config check --config
PATH` and `routes plan --config PATH`, with `MEDRE_HOME` set to the private
   MEDRE home. Do not run a second runtime for health checks. Review routes,
   explicitly enable the intended test route, and enable/start from openHop.
5. Use the existing dashboard or HA plugin lifecycle services to stop/start.
   The initial five-second upstream stop budget is shorter than MEDRE's
   default ten-second drain window. Apply and qualify the separate openHop
   timeout candidate before relying on managed stop. Until whole-host shutdown
   ordering and outer budgets are qualified, stop MEDRE explicitly while
   openHop is still running, verify clean exit, then stop openHop.

## Persistence and supervision

The manager supplies `OPENHOP_PLUGIN_ID=medre.bridge` and `OPENHOP_PLUGIN_DATA`.
The launcher rejects missing/unsafe configuration, holds a nonblocking launch
lock across `exec`, sets a dedicated `MEDRE_HOME` and replaces itself with the
installed MEDRE interpreter. It creates no subprocess supervisor, runs no
shell, and strips inherited `MEDRE_*` settings to avoid another bridge's config
or credentials leaking into this one. Python isolated mode excludes inherited
`PYTHONPATH` and user-site imports. The manager retains signal and process-group
ownership. The launch lock protects this wrapper, not arbitrary standalone
MEDRE invocations; do not run another bridge against the same identity or state.

Because MEDRE runs isolated, the plugin venv must satisfy its own dependency
closure. It can end up incomplete without any error at install time: when the
surrounding manager environment exports another Python environment through
`PYTHONPATH` — the Home Assistant add-on wrapper exports the repeater's user
site-packages this way — pip treats those copies as satisfying the plugin
wheel's requirements and skips installing them into the venv. MEDRE's isolated
interpreter never sees those copies, so the MeshCore adapter then reports its
SDK as missing. The launcher therefore verifies, before every start and in the
same isolated mode MEDRE will run under, that the dependency closure reachable
from the plugin, core and every installed MEDRE adapter is satisfied by the
plugin venv itself, including requested extras. Missing mandatory roots,
invalid metadata, direct-reference requirements and incompatible installed
versions fail closed. A repair installs only absent index dependencies using
`--no-deps` and binary wheels, then rechecks the closure in bounded rounds.
It preserves explicit pip index and certificate environment settings and
ignores pip configuration files, which can change the installation target
or force reinstalls. An interrupted repair leaves a marker in the venv.
The next start verifies the closure and clears the marker if it is complete.
An incomplete closure receives a bounded repair, and an inconsistent
installation fails closed with the manual-repair message. A
healthy venv uses local metadata and recorded-file size checks only. This is
not a package integrity attestation or replacement for SDK qualification.
The long-term fix belongs at installation time in the manager, not repeated
runtime repair.

`data/medre/` survives plugin upgrades. Back it up only under the project's
supported stopped-state procedure. Uninstall with data deletion is destructive.

## Home Assistant and status

Generic installed-plugin state, start/stop and settings work with the existing
HA integration. Set `live_status` to `true` to publish the heartbeat from MEDRE 0.3.0
to the plugin's `data/runtime.json`. The repeater's runtime endpoint
serves that file. The Home Assistant monitoring change adds read-only
sensors for installations that include it. An unsupported CLI flag fails startup rather than silently
claiming telemetry works. A stale heartbeat is not current health, and process
state is not recipient delivery evidence.

No openHop credentials, companion private key, MQTT broker, HA token or new
transport adapter is required. The companion TCP endpoint is unauthenticated;
confine it to the private network or loopback namespace. The plugin is trusted
code running under the repeater account, not a security sandbox.

## Development

`PYTHONPATH=src python -m pytest -q` executes launcher tests without a radio.
Build/verify/install the wheel, qualify actual core and SDK versions, then run
the deployment checks before publishing a catalogue entry. See `docs/qualification.md`.

The existing `data/medre` directory must remain private (mode 0700). Enabling
`live_status` requires the installed MEDRE CLI to advertise `--status-file`;
the launcher checks this once before exec.
