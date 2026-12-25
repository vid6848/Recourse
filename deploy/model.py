"""Serve the investigator's open model on a rented GPU. It speaks the common chat format, so any other server will do.

Run: uvx modal deploy deploy/model.py
"""
import subprocess

import modal

MODEL = "Qwen/Qwen3.8-27B-FP8"
REVISION = "c3a462cc3d38cf351f3b26cbd763469eeb74ef81"  # fixed, so that results can be repeated
MINUTES = 60

image = (
    modal.Image.from_registry("nvidia/cuda:12.9.0-devel-ubuntu22.04", add_python="3.12")
    .entrypoint([])
    .uv_pip_install("vllm==0.36.0")
    .env({"HF_XET_HIGH_PERFORMANCE": "1"})
)
app = modal.App("recourse-investigator")


# Requests without a proxy token are refused before they can start the GPU.
@app.server(
    image=image,
    gpu="L40S",
    max_containers=1,
    scaledown_window=5 * MINUTES,
    startup_timeout=20 * MINUTES,
    volumes={"/root/.cache/huggingface": modal.Volume.from_name("recourse-models", create_if_missing=True)},
    port=8000,
    target_concurrency=32,
)
class Server:
    @modal.enter()
    def start(self):
        self.process = subprocess.Popen(
            ["vllm", "serve", MODEL, "--revision", REVISION, "--served-model-name", "investigator"]
            + ["--host", "0.0.0.0", "--port", "8000", "--max-model-len", "24576", "--max-num-seqs", "32", "--gpu-memory-utilization", "0.92"]
            # Without this, a reply can fill up with blank space and never finish.
            + ["--structured-outputs-config", '{"backend": "xgrammar", "disable_any_whitespace": true}']
            + ["--reasoning-parser", "qwen3", "--limit-mm-per-prompt", '{"image": 0, "video": 0}']
        )

    @modal.exit()
    def stop(self):
        self.process.terminate()
