# -*- coding: utf-8 -*-
"""Generate a hardware-free interactive FUXA demo project and load it into localhost:1881."""

import argparse
import json
import time
import urllib.error
import urllib.request
from pathlib import Path


SOURCE_FUXAP = Path(r"D:\train\FUXA-master\client\dist\assets\project.demo.fuxap")
OUTPUT_JSON = Path(__file__).resolve().parent / "smarthmi_local_demo.json"
DEFAULT_SERVER_URL = "http://localhost:1881"


def replace_variable_src(obj, old_src: str, new_src: str):
    """Recursively update variableSrc / device references inside FUXA HMI config."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "variableSrc" and v == old_src:
                obj[k] = new_src
            else:
                replace_variable_src(v, old_src, new_src)
    elif isinstance(obj, list):
        for item in obj:
            replace_variable_src(item, old_src, new_src)


def build_local_demo(source_path: Path = SOURCE_FUXAP, output_path: Path = OUTPUT_JSON) -> dict:
    """Convert offline SiemensS7 demo project into a live in-memory FuxaServer demo."""
    if not source_path.exists():
        raise FileNotFoundError(f"Source FUXA demo not found: {source_path}")

    data = json.loads(source_path.read_text(encoding="utf-8-sig"))

    fuxa_server_device = {
        "id": "0",
        "name": "FuxaServer",
        "type": "FuxaServer",
        "enabled": True,
        "polling": 200,
        "property": {"address": "0.0.0.0"},
        "tags": {
            "Tag Bool": {
                "id": "Tag Bool",
                "name": "Tag Bool",
                "type": "number",
                "init": "0",
            },
            "Tag Byte": {
                "id": "Tag Byte",
                "name": "Tag Byte",
                "type": "number",
                "init": "35",
            },
        },
    }

    data["devices"] = {"0": fuxa_server_device}
    data["server"] = fuxa_server_device

    if "hmi" in data:
        replace_variable_src(data["hmi"], "Device A", "FuxaServer")
        # Set circular gauge maxValue to 100 so 0-100 slider fills it intuitively
        for view in data["hmi"].get("views", []):
            gauge = view.get("items", {}).get("BAG_e6690f03-af38495a")
            if gauge and "property" in gauge and "options" in gauge["property"]:
                gauge["property"]["options"]["maxValue"] = "100"

    for chart in data.get("charts", []):
        for line in chart.get("lines", []):
            if line.get("device") == "Device A":
                line["device"] = "FuxaServer"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def load_into_fuxa(project_data: dict, server_url: str = DEFAULT_SERVER_URL):
    """POST project JSON to FUXA and verify reload via GET /api/project."""
    base = server_url.rstrip("/")
    payload = json.dumps(project_data, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{base}/api/project",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        if resp.status not in (200, 201, 204):
            raise RuntimeError(f"POST /api/project failed with HTTP {resp.status}")

    # FUXA calls runtime.restart(true) asynchronously; wait briefly before verification
    time.sleep(2.2)

    with urllib.request.urlopen(f"{base}/api/project", timeout=10) as resp:
        if resp.status != 200:
            raise RuntimeError(f"GET /api/project failed with HTTP {resp.status}")
        loaded = json.loads(resp.read().decode("utf-8"))

    server_tags = loaded.get("devices", {}).get("0", {}).get("tags", {})
    if "Tag Bool" not in server_tags or "Tag Byte" not in server_tags:
        raise RuntimeError(f"Loaded project missing FuxaServer tags: {list(server_tags.keys())}")
    print(f"FUXA reloaded successfully at {base} with FuxaServer tags: {list(server_tags.keys())}")


def main():
    parser = argparse.ArgumentParser(description="Generate and load hardware-free FUXA demo project.")
    parser.add_argument("--server", default=DEFAULT_SERVER_URL, help="FUXA server URL")
    parser.add_argument("--no-load", action="store_true", help="Only generate JSON without uploading")
    args = parser.parse_args()

    data = build_local_demo()
    print(f"Generated hardware-free FUXA demo: {OUTPUT_JSON}")
    if not args.no_load:
        try:
            load_into_fuxa(data, args.server)
        except urllib.error.URLError as exc:
            raise SystemExit(
                f"Failed to connect to FUXA at {args.server}. Is FUXA running? Details: {exc}"
            )


if __name__ == "__main__":
    main()
