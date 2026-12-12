#!/usr/bin/env python3
"""Inspect ONNX signatures and attempt synthetic-input graph smoke tests.

IMPORTANT: A PASS here means ONNX Runtime executed the graph with synthetic
inputs. It does NOT prove Adobe preprocessing compatibility or visual quality.
"""
import argparse
import csv
import json
import os
import traceback
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort


MODEL_SUFFIXES = {".onnx"}

def shape_to_json(shape):
    return [int(x) if isinstance(x, (int, np.integer)) else str(x) for x in shape]

def make_shape(shape):
    dims = []
    for d in shape:
        if isinstance(d, (int, np.integer)) and int(d) > 0:
            dims.append(int(d))
        else:
            # Unknown/symbolic dimensions: use 1 for a minimal smoke test.
            dims.append(1)
    return dims

def make_input(meta):
    dtype_map = {
        "tensor(float)": np.float32,
        "tensor(float16)": np.float16,
        "tensor(double)": np.float64,
        "tensor(int64)": np.int64,
        "tensor(int32)": np.int32,
        "tensor(int16)": np.int16,
        "tensor(int8)": np.int8,
        "tensor(uint8)": np.uint8,
        "tensor(bool)": np.bool_,
    }
    if meta.type not in dtype_map:
        raise TypeError(f"Unsupported input type for synthetic test: {meta.type}")
    dtype = dtype_map[meta.type]
    shape = make_shape(meta.shape)
    # Zero tensors are intentionally neutral placeholders, not meaningful
    # image/model inputs. They are only for checking whether the graph executes.
    return np.zeros(shape, dtype=dtype)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-root", default="models")
    ap.add_argument("--output-dir", default="reports")
    args = ap.parse_args()

    root = Path(args.model_root)
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)

    rows = []
    details = []
    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in MODEL_SUFFIXES)

    for path in files:
        item = {
            "file": str(path),
            "checker": "NOT_RUN",
            "runtime_load": "NOT_RUN",
            "synthetic_smoke": "NOT_RUN",
            "inputs": [],
            "outputs": [],
            "error": "",
            "warning": "Synthetic zero-input execution is not a quality or Adobe-compatibility test."
        }
        try:
            model = onnx.load(str(path), load_external_data=True)
            onnx.checker.check_model(model)
            item["checker"] = "PASS"
        except Exception as e:
            item["checker"] = "FAIL"
            item["error"] = f"ONNX checker: {type(e).__name__}: {e}"
            details.append(item)
            rows.append(row_for(item))
            continue

        try:
            sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
            item["runtime_load"] = "PASS"
            item["inputs"] = [
                {"name": x.name, "type": x.type, "shape": shape_to_json(x.shape)}
                for x in sess.get_inputs()
            ]
            item["outputs"] = [
                {"name": x.name, "type": x.type, "shape": shape_to_json(x.shape)}
                for x in sess.get_outputs()
            ]
        except Exception as e:
            item["runtime_load"] = "FAIL"
            item["error"] = f"Runtime load: {type(e).__name__}: {e}"
            details.append(item)
            rows.append(row_for(item))
            continue

        try:
            feed = {meta.name: make_input(meta) for meta in sess.get_inputs()}
            result = sess.run(None, feed)
            item["synthetic_smoke"] = "PASS"
            item["output_shapes_actual"] = [list(x.shape) if hasattr(x, "shape") else None for x in result]
        except Exception as e:
            item["synthetic_smoke"] = "FAIL"
            item["error"] = f"Synthetic execution: {type(e).__name__}: {e}"

        details.append(item)
        rows.append(row_for(item))

    with (out / "model_report.json").open("w", encoding="utf-8") as f:
        json.dump({
            "model_count": len(files),
            "checker_pass": sum(x["checker"] == "PASS" for x in details),
            "runtime_load_pass": sum(x["runtime_load"] == "PASS" for x in details),
            "synthetic_smoke_pass": sum(x["synthetic_smoke"] == "PASS" for x in details),
            "models": details
        }, f, indent=2)

    with (out / "model_report.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "file", "checker", "runtime_load", "synthetic_smoke", "input_count",
            "output_count", "error"
        ])
        writer.writeheader()
        writer.writerows(rows)

    print(f"Models found: {len(files)}")
    print(f"Checker PASS: {sum(x['checker'] == 'PASS' for x in details)}")
    print(f"Runtime load PASS: {sum(x['runtime_load'] == 'PASS' for x in details)}")
    print(f"Synthetic smoke PASS: {sum(x['synthetic_smoke'] == 'PASS' for x in details)}")
    if not files:
        raise SystemExit("No .onnx files found in extracted archive.")

def row_for(item):
    return {
        "file": item["file"],
        "checker": item["checker"],
        "runtime_load": item["runtime_load"],
        "synthetic_smoke": item["synthetic_smoke"],
        "input_count": len(item["inputs"]),
        "output_count": len(item["outputs"]),
        "error": item["error"],
    }

if __name__ == "__main__":
    main()
