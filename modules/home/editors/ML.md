# ML workflow in Nixvim

Start Neovim from the project root inside its development shell. The tracer uses
python3 from PATH (CPython 3.11+), or set vim.g.ml_python to an absolute
interpreter path. Molten uses its own selected kernel.

Open the Python modules you want hints for and save them. Create a small
smoke.py that exercises one batch with num_workers=0. For example, with
a model that accepts RGB images and returns logits:

```python
import torch
from model import TireCNN

model = TireCNN().eval()
with torch.no_grad():
    images = torch.randn(2, 3, 128, 128)
    logits = model(images)
    assert logits.shape == (2, 3)
```

- `:MLTrace smoke.py` runs the saved script once. Omitting the path runs the current file.
- `<leader>mr` repeats the last trace. `<leader>ml` opens stdout and stderr.
- `:MLWatch smoke.py` runs immediately and again on Python saves under the working directory.
  Only use trusted scripts. Each run starts a fresh process with normal user permissions.
  Saves during a run are skipped. Avoid long training loops and large output.
- `:MLStop` or `<leader>ms` stops watching, signals the running process and clears hints.

Hints show the last observed assignment on each executed line in loaded project
buffers. They are snapshots, not static checks. In-place changes, attributes,
worker processes, compiled code and some optimized assignments can be missed.
Use eager mode and assign intermediate results to local names. Editing clears
that buffer's hints. A failure can still leave useful partial results.

For interactive work use `<leader>ni` to initialize Molten, separate cells with
`# %%`, and press `<leader>nc` to run a cell. Use `<leader>mi` on a variable
defined in that kernel to print metadata. The tracer does not share kernel state.

Run `python3 modules/home/editors/test_trace_ml.py` with NumPy to test the tracer.
