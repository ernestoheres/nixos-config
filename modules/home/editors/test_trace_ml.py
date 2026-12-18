"""Run with python test_trace_ml.py in a NumPy environment."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def test_trace():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        model = root / "example_model.py"
        script = root / "smoke.py"
        output = root / "result.json"
        model.write_text("def forward(x):\n    x = x.reshape(2, 3)\n    x = x.T\n    return x\n")
        script.write_text(
            "import numpy as np\nfrom example_model import forward\n"
            "y = forward(np.zeros(6, dtype=np.float32))\n"
            "raise ValueError('intentional')\n"
        )
        result = subprocess.run(
            [sys.executable, Path(__file__).with_name("trace_ml.py").resolve(),
             output, script, script, model], cwd=root, capture_output=True, text=True,
        )
        assert result.returncode and "ValueError: intentional" in result.stderr, result.stderr
        data = json.loads(output.read_text())
        assert data[str(model)]["2"]["x"] == "[2, 3] float32"
        assert data[str(model)]["3"]["x"] == "[3, 2] float32"
        assert data[str(script)]["3"]["y"] == "[3, 2] float32"


if __name__ == "__main__":
    test_trace()
