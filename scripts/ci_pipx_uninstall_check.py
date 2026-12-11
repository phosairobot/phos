"""Confirm pipx uninstalls PHOS without deleting user configuration or secrets."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path


def main() -> None:
    state_path = Path(os.environ["PHOS_CI_PERSIST_ROOT"]) / "ci-persistence.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    for entry in state.values():
        path = Path(entry["path"])
        assert path.is_file(), f"persistent PHOS data was removed: {path.name}"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest == entry["sha256"], f"persistent PHOS data changed: {path.name}"

    entrypoint = Path(os.environ["PHOS_CI_ENTRYPOINT"])
    assert not entrypoint.exists(), "pipx uninstall left the PHOS entry point installed"
    print("pipx uninstall removed the app and preserved configuration and credentials")


if __name__ == "__main__":
    main()
