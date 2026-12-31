"""Local hardware check. Run in a fresh process with the existing model files."""
import argparse
import json

import numpy as np

import changzhao as sdk
import parts_gpu
import segment_gpu


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify_session(first, repeat, expected_digest, adapter):
    for run in (first, repeat):
        require(run["provider"] == "DmlExecutionProvider", "Expected DirectML")
        require(run["model_sha256"] == expected_digest, "Model changed")
        require(adapter.lower() in run["adapter"].lower(), "Unexpected adapter")
    require(first["device_id"] == repeat["device_id"] and first["adapter"] == repeat["adapter"],
            "Adapter changed")
    require(not first["session_reused"] and first["gpu_events"] > 0, "No GPU profile")
    require(repeat["session_reused"] and repeat["initial_gpu_events"] == first["gpu_events"],
            "Expected reuse of the verified session")


def check(adapter):
    y, x = np.indices((480, 640))
    image = np.stack((x % 256, y % 256, (x + y) % 256), axis=-1).astype("uint8")
    original = image.copy()
    xy, confidence, pose = sdk.landmarks(image, gpu=adapter)
    scores, names, segmentation = sdk.segment(image, gpu=adapter, scores=True)
    xy2, confidence2, pose2 = sdk.landmarks(image, gpu=adapter)
    scores2, names2, segmentation2 = sdk.segment(image, gpu=adapter, scores=True)
    verify_session(pose, pose2, parts_gpu.POSE_SHA, adapter)
    verify_session(segmentation, segmentation2, segment_gpu.SHA, adapter)
    require(pose["device_id"] == segmentation["device_id"], "Models used different devices")
    require(names == names2 == segment_gpu.LABELS and len(names) == 6, "Unexpected classes")
    for coords, conf, probs in ((xy, confidence, scores), (xy2, confidence2, scores2)):
        require(coords.shape == (133, 2) and conf.shape == (133,), "Invalid landmark dimensions")
        require(np.isfinite(coords).all() and np.isfinite(conf).all(), "Invalid landmark values")
        require(probs.shape == (256, 256, 6), "Invalid mask dimensions")
        require(np.isfinite(probs).all() and probs.min() >= 0 and probs.max() <= 1, "Invalid scores")
        np.testing.assert_allclose(probs.sum(axis=2), 1, rtol=0, atol=1e-5)
    np.testing.assert_array_equal(image, original)
    np.testing.assert_array_equal(xy2, xy)
    np.testing.assert_allclose(confidence2, confidence, atol=1e-6, rtol=1e-5)
    np.testing.assert_allclose(scores2, scores, atol=1e-6, rtol=1e-5)
    return {"pose": [pose, pose2], "segmentation": [segmentation, segmentation2],
            "max_probability_delta": float(np.max(np.abs(scores - scores2))),
            "max_confidence_delta": float(np.max(np.abs(confidence - confidence2)))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpu", required=True, help="Unique hardware adapter name or substring")
    print(json.dumps(check(parser.parse_args().gpu), indent=2, allow_nan=False))
