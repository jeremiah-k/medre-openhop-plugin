"""The pin drift canary fails on material lag and stays quiet otherwise."""

import importlib.util
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


_MODULE = None


def drift_module():
    """The checker module, loaded once so exception classes stay identical."""
    global _MODULE
    if _MODULE is None:
        spec = importlib.util.spec_from_file_location(
            "pin_drift", ROOT / "scripts" / "pin_drift.py"
        )
        assert spec and spec.loader
        _MODULE = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_MODULE)
    return _MODULE


def index(**releases: tuple[str, tuple[str, ...]]):
    """A fetch function answering from a fixed in-memory release index."""

    def fetch(package: str) -> tuple[str, frozenset[str]]:
        latest, versions = releases[package]
        return latest, frozenset(versions)

    return fetch


def index_of_versions(**versions: tuple[str, ...]):
    """An index whose latest release is the last version listed."""
    return index(**{name: (chain[-1], chain) for name, chain in versions.items()})


def unreachable(package: str) -> tuple[str, frozenset[str]]:
    raise OSError("index down")


def run_main(monkeypatch, argv=None, *, fetch):
    module = drift_module()
    monkeypatch.chdir(ROOT)
    return module.main([] if argv is None else argv, fetch=fetch)


def test_the_tracked_pins_are_the_declared_exact_pins():
    module = drift_module()
    pinned = module.pinned_versions((ROOT / "pyproject.toml").read_bytes())
    assert pinned == {
        "medre": "0.3.5",
        "medre-adapter-meshcore": "0.3.3",
        "medre-adapter-meshtastic": "0.3.2",
    }


def test_patch_lag_stays_within_the_release_line():
    module = drift_module()
    assert module.classify("0.3.4", "0.3.5") == "patch"
    assert module.classify("0.3.9", "0.3.10") == "patch"
    assert module.classify("0.3", "0.3.1") == "patch"


def test_minor_and_major_lag_cross_the_threshold():
    module = drift_module()
    assert module.classify("0.3.9", "0.4.0") == "minor"
    assert module.classify("0.9.5", "1.0.0") == "minor"
    assert module.classify("0.3.5", "0.3.5") == "current"


def test_component_wise_comparison_does_not_rank_0_3_10_below_0_3_9():
    module = drift_module()
    assert module.classify("0.3.10", "0.3.9") == "current"


def test_review_splits_warnings_from_errors():
    module = drift_module()
    errors, warnings = module.review(
        {"medre": "0.3.5", "medre-adapter-meshcore": "0.3.3"},
        {
            "medre": ("0.3.5", frozenset({"0.3.5"})),
            "medre-adapter-meshcore": ("0.3.4", frozenset({"0.3.3", "0.3.4"})),
        },
    )
    assert errors == []
    assert warnings == [
        (
            "medre-adapter-meshcore",
            "0.3.3",
            "trails release 0.3.4 by patch versions",
        )
    ]


def test_a_pin_that_no_longer_resolves_is_an_error():
    module = drift_module()
    errors, warnings = module.review(
        {"medre": "0.3.1"},
        {"medre": ("0.3.5", frozenset({"0.3.5"}))},
    )
    assert warnings == []
    assert errors == [("medre", "0.3.1", "is not a released version (latest 0.3.5)")]


def test_patch_lag_warns_without_failing(capsys, monkeypatch):
    fetch = index_of_versions(
        medre=("0.3.5",),
        **{"medre-adapter-meshcore": ("0.3.3", "0.3.4")},
        **{"medre-adapter-meshtastic": ("0.3.2",)},
    )
    assert run_main(monkeypatch, fetch=fetch) == 0
    out = capsys.readouterr().out
    assert "Patch lag: medre-adapter-meshcore pin 0.3.3 trails release 0.3.4" in out
    assert "::warning::" not in out
    assert "::error::" not in out
    assert "pinned" not in out, "quiet runs print no per-pin detail"


def test_minor_lag_fails_the_run(capsys, monkeypatch):
    fetch = index_of_versions(
        medre=("0.3.5",),
        **{"medre-adapter-meshcore": ("0.3.3", "0.4.1")},
        **{"medre-adapter-meshtastic": ("0.3.2",)},
    )
    assert run_main(monkeypatch, fetch=fetch) == 1
    errors = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("::error::")
    ]
    assert errors == [
        "::error::medre-adapter-meshcore pin 0.3.3 trails release 0.4.1 "
        "by a minor version or more"
    ]


def test_dispatch_prints_the_full_detail(capsys, monkeypatch):
    fetch = index_of_versions(
        medre=("0.3.5",),
        **{"medre-adapter-meshcore": ("0.3.3",)},
        **{"medre-adapter-meshtastic": ("0.3.2",)},
    )
    assert run_main(monkeypatch, ["--verbose"], fetch=fetch) == 0
    out = capsys.readouterr().out
    assert "medre: pinned 0.3.5, released 0.3.5" in out
    assert "medre-adapter-meshcore: pinned 0.3.3, released 0.3.3" in out
    assert "medre-adapter-meshtastic: pinned 0.3.2, released 0.3.2" in out


def test_a_missing_package_is_an_error(capsys, monkeypatch):
    module = drift_module()

    def fetch(package: str):
        if package == "medre":
            raise module.IndexMiss(package)
        return ("0.3.3", frozenset({"0.3.3"}))

    assert run_main(monkeypatch, fetch=fetch) == 1
    out = capsys.readouterr().out
    assert "::error::medre pin 0.3.5 is missing from the index" in out


def test_an_unreachable_index_is_reported_as_incomplete(monkeypatch):
    assert run_main(monkeypatch, fetch=unreachable) == 2


def test_a_pyproject_without_exact_pins_is_reported_as_incomplete(
    tmp_path, capsys, monkeypatch
):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        '[project]\nname = "x"\ndependencies = ["medre>=0.3.5"]\n',
        encoding="utf-8",
    )
    exit_code = drift_module().main(
        ["--pyproject", str(pyproject)], fetch=index_of_versions(medre=("0.3.5",))
    )
    assert exit_code == 2
    assert "no exact pins" in capsys.readouterr().err


def test_the_canary_is_a_read_only_scheduled_report():
    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "pin-drift.yml").read_text(encoding="utf-8")
    )
    assert workflow["permissions"] == {"contents": "read"}
    assert set(workflow[True]) == {"schedule", "workflow_dispatch"}  # YAML `on:` dance
    steps = workflow["jobs"]["pin-drift"]["steps"]
    commands = " ".join(step.get("run", "") for step in steps)
    assert "scripts/pin_drift.py" in commands
    assert "git push" not in commands
    assert "gh " not in commands


def test_index_ignores_yanked_empty_and_prerelease_candidates(monkeypatch):
    import io
    import json

    module = drift_module()
    payload = {
        "info": {"version": "9.0.0rc1"},
        "releases": {
            "0.3.5": [{"yanked": False}],
            "0.3.6": [{"yanked": False}],
            "0.4.0": [{"yanked": True}],
            "0.5.0": [],
            "9.0.0rc1": [{"yanked": False}],
        },
    }
    monkeypatch.setattr(
        module.urllib.request,
        "urlopen",
        lambda *a, **kw: io.BytesIO(json.dumps(payload).encode()),
    )
    latest, available = module.fetch_releases("medre")
    assert latest == "0.3.6"
    assert "0.4.0" not in available and "0.5.0" not in available
    assert module.review({"medre": "0.4.0"}, {"medre": (latest, available)})[0]


def test_unsupported_version_comparison_is_incomplete(capsys, monkeypatch):
    fetch = index_of_versions(
        medre=("0.3.5", "0.4.0rc1"),
        **{
            "medre-adapter-meshcore": ("0.3.3",),
            "medre-adapter-meshtastic": ("0.3.2",),
        },
    )
    assert run_main(monkeypatch, fetch=fetch) == 2
    assert "cannot compare versions" in capsys.readouterr().err
