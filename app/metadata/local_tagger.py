"""Pinned WD ViT v3 ONNX inference on local image bytes only."""
import csv
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from PIL import Image, ImageOps

import app.metadata.metadata_providers as metadata_providers
from config.paths import model_dir as configured_model_dir

MODEL_ID = "SmilingWolf/wd-vit-tagger-v3"
MODEL_REVISION = "1a42a2f7fa13f005a8a040d0a68e16523865f562"  # official v2.0 tag
MODEL_SHA256 = "35f23693620b668f4d53fd3c62bf65e40af739bc52c7eb0fbc49258b58d065b6"
LABEL_SHA256 = "298633d94d0031d2081c0893f29c82eab7f0df00b08483ba8f29d1e979441217"
_loaded = None


def model_dir():
    return configured_model_dir(MODEL_REVISION)


@lru_cache(maxsize=4)
def check_file(path, size, modified, expected):
    digest = sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise RuntimeError(f"模型文件校验失败：{Path(path).name}")


def verified_paths():
    root = model_dir()
    paths = [root / "model.onnx", root / "selected_tags.csv"]
    for path, digest in zip(paths, (MODEL_SHA256, LABEL_SHA256)):
        if not path.is_file():
            raise RuntimeError(f"缺少模型文件：{path.name}")
        stat = path.stat()
        check_file(str(path), stat.st_size, stat.st_mtime_ns, digest)
    return paths


def status():
    try:
        verified_paths()
        state, error = "ready", None
    except (OSError, RuntimeError) as problem:
        state, error = "unavailable", str(problem)
    return {"id": MODEL_ID, "sourceUrl": "https://huggingface.co/SmilingWolf/wd-vit-tagger-v3",
            "license": "Apache-2.0", "revision": MODEL_REVISION, "release": "v2.0",
            "device": "CPUExecutionProvider", "status": state, "error": error,
            "modelSha256": MODEL_SHA256, "labelsSha256": LABEL_SHA256}


def load():
    global _loaded
    model_path, label_path = verified_paths()
    if _loaded is not None:
        return _loaded
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    model = ort.InferenceSession(str(model_path), sess_options=options, providers=["CPUExecutionProvider"])
    with label_path.open(newline="", encoding="utf-8") as source:
        labels = [(row["name"], int(row["category"])) for row in csv.DictReader(source)]
    input_info, output_info = model.get_inputs()[0], model.get_outputs()[0]
    if (len(labels) != output_info.shape[-1] or len(input_info.shape) != 4 or
            input_info.shape[1] != input_info.shape[2] or input_info.shape[3] != 3):
        raise RuntimeError("ONNX 输入或标签数量与固定模型不一致。")
    _loaded = (model, labels, input_info.name, output_info.name, input_info.shape[1])
    return _loaded


def prepare(image, size):
    """Official white alpha composite, square padding, bicubic resize, float32 BGR."""
    import numpy as np
    image = ImageOps.exif_transpose(image).convert("RGBA")
    canvas = Image.new("RGBA", image.size, (255, 255, 255, 255))
    canvas.alpha_composite(image)
    rgb = canvas.convert("RGB")
    side = max(rgb.size)
    square = Image.new("RGB", (side, side), (255, 255, 255))
    square.paste(rgb, ((side - rgb.width) // 2, (side - rgb.height) // 2))
    if side != size:
        square = square.resize((size, size), Image.Resampling.BICUBIC)
    return np.expand_dims(np.asarray(square, dtype=np.float32)[:, :, ::-1], axis=0)


def infer(session, media, rules):
    model, labels, input_name, output_name, size = load()
    with metadata_providers.original_stream(session, media) as source:
        with Image.open(source) as image:
            image.seek(0)
            batch = prepare(image, size)
    scores = model.run([output_name], {input_name: batch})[0][0]
    candidates = [{"name": name, "category": "general" if category == 0 else "character",
                   "score": float(score)} for (name, category), score in zip(labels, scores)
                  if (category == 0 and score >= rules["generalThreshold"] or
                      category == 4 and score >= rules["characterThreshold"])]
    return sorted(candidates, key=lambda value: value["score"], reverse=True)[:rules["maxTags"]]
