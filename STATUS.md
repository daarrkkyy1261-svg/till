# Till — build status (updated 2026-12-23 21:46 IST)

## Environment (re-create every run)
export TILL_MODEL_DIR=/workspace/vp/models TILL_LLAMA_BIN=/workspace/vp/llama-b11938 TILL_THREADS=1
- Weights: /workspace/vp/models/{VisionPsy2-850M-q4_k_m-imat.gguf, mmproj-VisionPsy2-850M-q8.gguf}
- llama.cpp b11938 prebuilt binaries: /workspace/vp/llama-b11938/{llama-server,llama-mtmd-cli}
- Machine: 1 vCPU, 2 GB RAM, no GPU. ~25-30 s per receipt at image-max-tokens 2048.
- Background processes do NOT survive a bash call; keep each call under 120 s and chunk work.

## Done
- Model access verified (public Apache-2.0, HF qvac/VisionPsy2-850M-GGUF), runs locally.
- DoraHacks pre-registration done as daarrkkyy1261 (page now shows Unregister; 275 hackers).
- Modules: till/model.py (server + logprobs), till/extract.py (prompt, JSON spans, per-field token confidence),
  till/validate.py (ISO currency, date order by locale, line arithmetic, single-error repair),
  till/match.py (one-to-one reconciliation, duplicates), till/calibrate.py (isotonic + risk-bounded threshold).
- eval/gen_data.py (synthetic receipts + statement + anomalies), eval/run_eval.py (chunked, resumable).
- eval/runs/synthetic.jsonl: first 3 receipts, all 5 fields + all items correct.
- json_schema constrained decoding works on this llama-server build (valid JSON guaranteed).

## Next (in order)
1. `python3 eval/gen_data.py --out data/synthetic --count 36 --seed 7` (regenerate bigger set).
2. Run eval in chunks of 4 until synthetic is complete, then SROIE sample (40 images).
3. Write eval/report.py -> RESULTS.md tables: field accuracy, calibration curve, coverage at 1/2/5% risk,
   arithmetic catches, per-degradation breakdown, timings.
4. Prompt variants on a dev split (currency as ISO, date as YYYY-MM-DD) — pick on dev, report on test.
5. Ledger CLI + local web UI (stdlib http.server + vanilla JS), correction queue, adaptation loop.
6. Tests, README, scripts/download_model.sh + build_llama.sh, one-command demo.
7. Jan 11-17: substantive build/improvement in the window, demo video, submission, tracker row.
