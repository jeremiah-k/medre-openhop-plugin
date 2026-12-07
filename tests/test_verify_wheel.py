"""The wheel smoke plants its stand-in closure from the wheel's own pins."""

import importlib.util
import io
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def smoke_module():
    spec = importlib.util.spec_from_file_location(
        "verify_wheel", ROOT / "scripts" / "verify_wheel.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def smoke_archive(metadata: str) -> zipfile.ZipFile:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("medre_openhop_plugin-0.3.0.dist-info/METADATA", metadata)
    return zipfile.ZipFile(buffer)


def metadata_with(*requirements: str) -> str:
    rows = "".join(f"Requires-Dist: {req}\n" for req in requirements)
    return f"Metadata-Version: 2.1\nName: medre-openhop-plugin\nVersion: 0.3.0\n{rows}"


@pytest.mark.parametrize(
    "requirements",
    [
        (
            "medre==0.3.0",
            "medre-adapter-meshcore==0.3.0",
            "medre-adapter-meshtastic==0.3.0",
        ),
        (
            "medre==0.3.3",
            "medre-adapter-meshcore==0.3.0",
            "medre-adapter-meshtastic==0.3.0",
        ),
        (
            "medre==0.3.0",
            "medre-adapter-meshcore==0.3.2",
            "medre-adapter-meshtastic==0.3.0",
        ),
        (
            "medre==0.3.0",
            "medre-adapter-meshcore==0.3.0",
            "medre-adapter-meshtastic==0.3.2",
        ),
    ],
)
def test_planted_versions_follow_the_wheel_pins(requirements):
    module = smoke_module()
    with smoke_archive(metadata_with(*requirements)) as archive:
        pins = module._planted_versions(archive)
    assert pins == {
        module._canonical(req.split("==")[0]): req.split("==")[1]
        for req in requirements
    }


def test_exact_pins_are_read_from_a_realistic_metadata_block():
    module = smoke_module()
    metadata = (
        "Metadata-Version: 2.4\n"
        "Name: medre-openhop-plugin\n"
        "Version: 0.3.0\n"
        "Requires-Dist: medre-adapter-meshcore==0.3.0\n"
        "Requires-Dist: medre==0.3.0\n"
        "Requires-Dist: medre-adapter-meshtastic==0.3.0\n"
    )
    with smoke_archive(metadata) as archive:
        pins = module._planted_versions(archive)
    assert pins == {
        "medre": "0.3.0",
        "medre-adapter-meshcore": "0.3.0",
        "medre-adapter-meshtastic": "0.3.0",
    }


def test_a_ranged_pin_refuses_the_smoke():
    module = smoke_module()
    metadata = metadata_with(
        "medre>=0.3.0",
        "medre-adapter-meshcore==0.3.0",
        "medre-adapter-meshtastic==0.3.0",
    )
    with smoke_archive(metadata) as archive:
        with pytest.raises(AssertionError, match=r"exact pins for \['medre'\]"):
            module._planted_versions(archive)


def test_a_missing_root_pin_refuses_the_smoke():
    module = smoke_module()
    metadata = metadata_with("medre==0.3.3", "medre-adapter-meshcore==0.3.2")
    with smoke_archive(metadata) as archive:
        with pytest.raises(
            AssertionError, match="exact pins.*medre-adapter-meshtastic"
        ):
            module._planted_versions(archive)
