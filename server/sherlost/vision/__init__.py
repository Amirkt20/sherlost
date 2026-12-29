import os

os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")  # ONNX Runtime reports usage to Microsoft unless told not to

from .eyes import Eyes, Sight  # noqa: E402

__all__ = ["Eyes", "Sight"]
