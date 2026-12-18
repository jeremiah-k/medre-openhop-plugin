# MEDRE openHop plugin

Candidate managed deployment of MEDRE as an external openHop Repeater service
plugin. Uses the existing MeshCore TCP adapter; openHop owns the companion
identity, packet routing and radio. MEDRE owns cross-network routes. Neither
process imports the other project's Python modules.

**Qualification status:** development candidate; not published or qualified for
live RF or Home Assistant OS deployment. Do not enable production routes until
the MEDRE hardware lab's openHop interoperability work passes. The integration
adds no transport adapter: MEDRE connects to a dedicated openHop virtual
companion through the existing MeshCore TCP adapter, while openHop keeps the
companion identity and radio. The qualified openHop core and repeater revisions
are fork pins recorded by the hardware lab; nothing is merged upstream yet, and
upstreaming tighter integration remains pending.

## Install and configure

1. Build a wheel from the pinned source environment (`uv build --wheel`). The
   wheel contains the manager's schema-1 manifest and settings defaults. Its
   direct requirements are the exact pins declared in `pyproject.toml`, the
   single place that names them. Use a controlled
   wheel source for reproducible installs; the plugin manager's wheel checksum
   does not lock transitive dependencies. Check Python >=3.11 and native SDK
   availability on the actual target (including ARM64).
2. Install the local wheel from openHop's Plugins dashboard. Keep the new
   plugin disabled. Catalogue installations auto-enable in this openHop
   revision; do not publish a catalogue entry before onboarding is qualified. Create a **dedicated** virtual companion in openHop with its own
   identity, channel configuration and private TCP listener. No connectivity
   probes or second clients against a companion already in use.
3. As the repeater service account, create the private YAML at
   `<plugin data>/medre/config.yaml` (mode 0600), using the
   [MEDRE configuration guide](https://github.com/jeremiah-k/medre/blob/main/docs/ops/configuration.md).
   [The example bridge](examples/bridge.yaml) starts with disabled routes. Replace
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

The launcher reads the manager's `config.json` settings and the `runtime.json`
status heartbeat through one bounded reader: the file is opened with
`O_NOFOLLOW` and `O_NONBLOCK` and validated on the opened descriptor, so a
symlink or FIFO substituted before the read is rejected instead of followed or
blocking, and reads are capped at 16 KiB. Content must be UTF-8 with an
optional byte-order mark; duplicate keys, non-finite numbers, invalid UTF-8
and non-object documents fail closed.

Because MEDRE runs isolated, the plugin venv must satisfy its own dependency
closure. It can end up incomplete without any error at install time: when the
surrounding manager environment exports another Python environment through
`PYTHONPATH` — the Home Assistant add-on wrapper exports the repeater's user
site-packages this way — pip treats those copies as satisfying the plugin
wheel's requirements and skips installing them into the venv. MEDRE's isolated
interpreter never sees those copies, so the MeshCore adapter then reports its
SDK as missing.

The launcher therefore verifies, before every start and in the same isolated
mode MEDRE will run under, that the dependency closure reachable from the
plugin, core and every installed MEDRE adapter is satisfied by the plugin venv
itself, including requested extras. Missing mandatory roots, invalid metadata,
direct-reference requirements and incompatible installed versions fail closed.
A repair installs only absent index dependencies using `--no-deps` and binary
wheels, then rechecks the closure in bounded rounds. It preserves explicit pip
index and certificate environment settings and ignores pip configuration
files, which can change the installation target or force reinstalls.

An interrupted repair leaves a marker in the venv. The next start verifies the
closure and clears the marker if it is complete. An incomplete closure
receives a bounded repair, and an inconsistent installation fails closed with
the manual-repair message. A healthy venv uses local metadata and
recorded-file size checks only. This is not a package integrity attestation or
replacement for SDK qualification. The long-term fix belongs at installation
time in the manager, not repeated runtime repair.

`data/medre/` survives plugin upgrades. Back it up only under the project's
supported stopped-state procedure. Uninstall with data deletion is destructive.

## Home Assistant and status

Generic plugin state, start/stop, and settings work with the existing HA
integration. The optional `live_status` setting defaults to `false`.
MEDRE 0.3.5 supports `run --status-file`. When enabled, it writes a content-free
heartbeat to `data/runtime.json` for the manager's runtime endpoint. The
Home Assistant monitoring extension can expose it through read-only sensors
when installed separately.

Check heartbeat freshness before treating a sensor value as current. Verify
message delivery from the receiving client.

No openHop credentials, companion private key, MQTT broker, HA token or new
transport adapter is required. The companion TCP endpoint is unauthenticated;
confine it to the private network or loopback namespace. The plugin is trusted
code running under the repeater account, not a security sandbox.

## Development

`PYTHONPATH=src python -m pytest -q` executes launcher tests without a radio.
Build/verify/install the wheel, qualify actual core and SDK versions, then run
lab campaigns before publishing a catalogue entry. See `docs/qualification.md`.

Keep the existing `data/medre` directory private (mode 0700). When `live_status`
is enabled, the launcher checks for `--status-file` before starting MEDRE.
