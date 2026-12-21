"""Report local inference options without opening audio devices or starting a model."""

import json
import os
from ctypes.util import find_library
from pathlib import Path

import psutil


def detect():
    cpu = Path("/proc/cpuinfo").read_text().splitlines()
    devices = []
    for device in Path("/sys/class/drm").glob("card[0-9]*/device/uevent"):
        devices.extend(x for x in device.read_text().splitlines() if x.startswith("PCI_ID="))
    providers = []
    try:
        import onnxruntime as ort
    except ImportError:
        pass
    else:
        ort.disable_telemetry_events()
        providers = ort.get_available_providers()
    return {
        "cpu": next((x.split(":")[-1].strip() for x in cpu if x.startswith("model name")), ""),
        "threads": len(os.sched_getaffinity(0)),
        "memory_gib": round(psutil.virtual_memory().total / 2**30, 2),
        "display_devices": devices,
        "cuda_driver": find_library("cuda"),
        "ort_providers": providers,
        "selected": "cpu",
    }


if __name__ == "__main__":
    print(json.dumps(detect(), indent=2))
