"""Local VisionPsy2 inference server.

Till talks to llama.cpp's `llama-server` (OpenAI-compatible) running VisionPsy2-850M
with its Q8_0 vision projector. Everything stays on the machine: no network calls.

The wrapper exists for three reasons:
  * the model is loaded once and reused (mmap load is ~2 s, each request is seconds),
  * we need per-token log-probabilities, which the chat-completions API exposes,
  * the rest of the code should not care how the weights are served.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

DEFAULT_MODEL_DIR = Path(os.environ.get("TILL_MODEL_DIR", Path(__file__).resolve().parent.parent / "models"))
LM_NAME = "VisionPsy2-850M-q4_k_m-imat.gguf"
MMPROJ_NAME = "mmproj-VisionPsy2-850M-q8.gguf"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def image_data_uri(path: str | Path) -> str:
    path = Path(path)
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


@dataclass
class ModelReply:
    text: str
    tokens: list[str] = field(default_factory=list)
    logprobs: list[float] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0

    def char_offsets(self) -> list[tuple[int, int]]:
        """Character span of each generated token inside `text`."""
        spans, pos = [], 0
        for tok in self.tokens:
            spans.append((pos, pos + len(tok)))
            pos += len(tok)
        return spans


class ModelServer:
    """A llama-server process running VisionPsy2, or a connection to one already running."""

    def __init__(
        self,
        model_dir: str | Path | None = None,
        bin_dir: str | Path | None = None,
        threads: int | None = None,
        ctx: int = 3072,
        parallel: int = 1,
        image_min_tokens: int = 1024,
        image_max_tokens: int = 1024,
        external_url: str | None = None,
        log_path: str | Path | None = None,
    ) -> None:
        self.model_dir = Path(model_dir or DEFAULT_MODEL_DIR)
        self.bin_dir = Path(bin_dir or os.environ.get("TILL_LLAMA_BIN", self.model_dir.parent / "llama"))
        self.threads = threads or int(os.environ.get("TILL_THREADS", max(1, (os.cpu_count() or 1))))
        self.ctx = ctx
        self.parallel = parallel
        self.image_min_tokens = image_min_tokens
        self.image_max_tokens = image_max_tokens
        self.log_path = Path(log_path or "/tmp/till-server.log")
        self.proc: subprocess.Popen | None = None
        self.url = external_url.rstrip("/") if external_url else ""
        self._owned = external_url is None

    # -- lifecycle ---------------------------------------------------------
    def start(self, timeout: float = 180.0) -> "ModelServer":
        if self.url:
            self._wait_healthy(timeout)
            return self
        lm, mmproj = self.model_dir / LM_NAME, self.model_dir / MMPROJ_NAME
        for p in (lm, mmproj):
            if not p.exists():
                raise FileNotFoundError(f"missing weights: {p} (run scripts/download_model.sh)")
        exe = self.bin_dir / "llama-server"
        if not exe.exists():
            raise FileNotFoundError(f"missing {exe} (run scripts/build_llama.sh)")
        port = _free_port()
        cmd = [
            str(exe), "-m", str(lm), "--mmproj", str(mmproj),
            "-t", str(self.threads), "-c", str(self.ctx), "--jinja",
            "--parallel", str(self.parallel),
            "--host", "127.0.0.1", "--port", str(port),
            "--image-min-tokens", str(self.image_min_tokens),
            "--image-max-tokens", str(self.image_max_tokens),
        ]
        env = dict(os.environ, LD_LIBRARY_PATH=str(self.bin_dir))
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log = open(self.log_path, "wb")
        self.proc = subprocess.Popen(cmd, stdout=self._log, stderr=subprocess.STDOUT, env=env)
        self.url = f"http://127.0.0.1:{port}"
        self._wait_healthy(timeout)
        return self

    def _wait_healthy(self, timeout: float) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                raise RuntimeError(f"llama-server exited early, see {self.log_path}")
            try:
                with urllib.request.urlopen(f"{self.url}/health", timeout=2) as r:
                    if r.status == 200:
                        return
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.5)
        raise TimeoutError(f"llama-server did not become healthy in {timeout}s")

    def stop(self) -> None:
        if self.proc is not None and self._owned:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def __enter__(self) -> "ModelServer":
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()

    # -- inference ---------------------------------------------------------
    def chat(
        self,
        prompt: str,
        images: Iterable[str | Path] = (),
        max_tokens: int = 512,
        temperature: float = 0.0,
        top_p: float | None = None,
        want_logprobs: bool = True,
        seed: int | None = 0,
    ) -> ModelReply:
        content: list[dict[str, Any]] = [
            {"type": "image_url", "image_url": {"url": image_data_uri(p)}} for p in images
        ]
        content.append({"type": "text", "text": prompt})
        body: dict[str, Any] = {
            "messages": [{"role": "user", "content": content}],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        if top_p is not None:
            body["top_p"] = top_p
        if seed is not None:
            body["seed"] = seed
        if want_logprobs:
            body["logprobs"] = True
            body["top_logprobs"] = 1
        started = time.time()
        req = urllib.request.Request(
            f"{self.url}/v1/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=900) as r:
            payload = json.load(r)
        elapsed = time.time() - started
        choice = payload["choices"][0]
        text = choice["message"]["content"] or ""
        tokens: list[str] = []
        logprobs: list[float] = []
        lp = choice.get("logprobs") or {}
        for item in lp.get("content") or []:
            tokens.append(item.get("token", ""))
            logprobs.append(float(item.get("logprob", 0.0)))
        usage = payload.get("usage") or {}
        return ModelReply(
            text=text,
            tokens=tokens,
            logprobs=logprobs,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            seconds=elapsed,
        )
