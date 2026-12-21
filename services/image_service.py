"""Image validation, quality checks, and inference.

Inference priority:
  1. Local ONNX model (models/pet_health.onnx + models/metadata.json) – offline, in-process.
  2. Remote inference service (IMAGE_INFERENCE_URL in .env) – optional hosted microservice.
  3. Quality-check-only mode if neither is available.
"""
import io, json, os, logging
from PIL import Image, ImageOps, ImageFilter, ImageStat, UnidentifiedImageError
import config

log = logging.getLogger("pawlife.image")
Image.MAX_IMAGE_PIXELS = config.MAX_IMAGE_PIXELS  # decompression-bomb guard
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
SPECIES = {"dog", "cat"}
with open(os.path.join(os.path.dirname(__file__), "..", "ai", "image_classes.json"), encoding="utf-8") as f:
    CLASSES = json.load(f)["classes"]


class ImageRejected(ValueError):
    """The upload cannot be used; the message is safe to show the user."""


def prepare_image(data, *, document=False):
    """Decode, validate, strip metadata and re-encode as JPEG. Returns (jpeg_bytes, quality_problem|None)."""
    if not data:
        raise ImageRejected("Choose a photo to upload.")
    if len(data) > config.MAX_IMAGE_MB * 1024 * 1024:
        raise ImageRejected(f"The photo is larger than {config.MAX_IMAGE_MB} MB.")
    try:
        probe = Image.open(io.BytesIO(data))
        fmt = probe.format
        if fmt not in ALLOWED_FORMATS or getattr(probe, "is_animated", False):
            raise ImageRejected("Use a still JPEG, PNG or WebP image.")
        if probe.width * probe.height > config.MAX_IMAGE_PIXELS:
            raise ImageRejected("Image exceeds the allowed pixel count.")
        probe.verify()
        img = Image.open(io.BytesIO(data))
        img.load()
    except ImageRejected:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        raise ImageRejected("That file is not a readable JPEG, PNG or WebP image.")
    if fmt not in ALLOWED_FORMATS:
        raise ImageRejected("Only JPEG, PNG or WebP photos are accepted.")
    if min(img.size) < config.MIN_IMAGE_SIDE:
        raise ImageRejected(f"The photo is too small. Use one at least {config.MIN_IMAGE_SIDE} pixels wide and tall.")
    img = ImageOps.exif_transpose(img).convert("RGB")   # fixes rotation; re-encoding drops EXIF/GPS
    img.thumbnail((2048, 2048) if document else (1024, 1024))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=90)
    return out.getvalue(), quality_problem(img)


def quality_problem(img):
    """Cheap heuristic checks so blurry/dark photos are reported as 'unable to assess'."""
    g = img.convert("L")
    g.thumbnail((512, 512))
    mean = ImageStat.Stat(g).mean[0]
    if mean < 45:
        return "The photo is too dark."
    if mean > 235:
        return "The photo is too bright or washed out."
    edges = g.filter(ImageFilter.FIND_EDGES)
    w, h = edges.size
    # PIL leaves a bright 1px border after FIND_EDGES; crop it so every image isn't "sharp".
    sharp = ImageStat.Stat(edges.crop((3, 3, w - 3, h - 3))).var[0]
    if sharp < config.IMAGE_BLUR_THRESHOLD:
        return "The photo looks blurry."
    return None


def _score_pairs(payload):
    if isinstance(payload.get("scores"), dict):
        pairs = {k: float(v) for k, v in payload["scores"].items()}
    elif "predicted_category" in payload and "model_score" in payload:
        pairs = {payload["predicted_category"]: float(payload["model_score"])}
    else:
        raise ValueError("no scores")
    if not pairs or any(k not in CLASSES for k in pairs) or any(not 0.0 <= v <= 1.0 for v in pairs.values()):
        raise ValueError("unknown class or score out of range")
    return pairs


def _run_local(jpeg_bytes, species):
    """Try the local ONNX model. Returns a payload dict or raises."""
    from services import local_model
    if not local_model.model_available():
        raise FileNotFoundError("Local model not available")
    img = Image.open(io.BytesIO(jpeg_bytes)).convert("RGB")
    result = local_model.predict(img)
    return result  # {"scores": {...}, "model_version": str}


def _run_remote(jpeg_bytes, species):
    """Try the remote inference service. Returns a payload dict or raises."""
    import requests
    r = requests.post(
        config.IMAGE_INFERENCE_URL,
        headers={"Authorization": f"Bearer {config.IMAGE_INFERENCE_KEY}"} if config.IMAGE_INFERENCE_KEY else {},
        files={"image": ("image.jpg", jpeg_bytes, "image/jpeg")},
        data={"species": species},
        timeout=config.IMAGE_TIMEOUT)
    r.raise_for_status()
    return r.json()


def _build_result(base, scores, model_version):
    top, score = max(scores.items(), key=lambda kv: kv[1])
    base["model_version"] = str(model_version or "")[:60] or None
    # All class scores sorted descending — used by the front-end confidence bars
    all_scores = sorted(
        [{"key": k, "label": CLASSES[k]["label"], "score": round(v, 3)}
         for k, v in scores.items()],
        key=lambda x: -x["score"]
    )
    if score < config.IMAGE_MIN_SCORE:
        return {**base, "status": "uncertain", "model_score": round(score, 3),
                "all_scores": all_scores,
                "message": "The model is not confident enough to say what this photo shows. "
                           "Try a clearer, well-lit photo, or book a consultation if you are worried."}
    return {**base, "status": "completed", "predicted_category": top,
            "category_label": CLASSES[top]["label"], "model_score": round(score, 3),
            "all_scores": all_scores, "uncertain": False, "next_step": CLASSES[top]["next"],
            "message": "This is an AI visual screening result, not a veterinary diagnosis."}


def _check_species(jpeg_bytes, claimed_species: str) -> str | None:
    """Return a human-readable warning string when the image species doesn't match, or None."""
    try:
        from services import local_model
        if not local_model.species_model_available():
            return None
        img = Image.open(io.BytesIO(jpeg_bytes)).convert("RGB")
        result = local_model.detect_species(img)
        if result is None:
            return None
        detected = result["species"]
        conf = result["confidence"]
        # Only warn when we're confident enough (>= 65 %) and species differs
        if conf >= 0.65 and detected != claimed_species:
            return (
                f"The photo looks like a <strong>{detected}</strong> ({conf:.0%} confidence) "
                f"but you selected <strong>{claimed_species}</strong>. "
                "If this is intentional you can ignore this message; otherwise select the correct species and try again."
            )
    except Exception as exc:
        log.warning("Species check failed: %s", exc)
    return None


def screen(jpeg_bytes, species, quality_issue=None):
    """Return a result dict. status: completed | uncertain | unable_to_assess | unavailable."""
    base = {"species": species, "predicted_category": None, "category_label": None, "model_score": None,
            "uncertain": True, "model_version": None, "next_step": None,
            "species_warning": _check_species(jpeg_bytes, species)}

    if quality_issue:
        return {**base, "status": "unable_to_assess",
                "message": quality_issue + " Retake it in good, even light with the affected area in focus."}

    # --- 1. Local ONNX model (offline, preferred) --------------------------------
    try:
        payload = _run_local(jpeg_bytes, species)
        if payload.get("status") == "unsupported":
            return {**base, "status": "unable_to_assess",
                    "message": "This photo does not show an area the model can assess."}
        scores = _score_pairs(payload)
        return _build_result(base, scores, payload.get("model_version"))
    except FileNotFoundError:
        pass  # model not trained yet, try remote
    except Exception as exc:
        log.warning("Local model inference failed: %s", type(exc).__name__)

    # --- 2. Remote inference service (optional) ----------------------------------
    if config.IMAGE_INFERENCE_URL:
        try:
            payload = _run_remote(jpeg_bytes, species)
            if payload.get("status") == "unsupported":
                return {**base, "status": "unable_to_assess",
                        "message": "This photo does not show an area the model can assess."}
            scores = _score_pairs(payload)
            return _build_result(base, scores, payload.get("model_version"))
        except Exception as exc:
            log.warning("Remote inference failed: %s", type(exc).__name__)

    # --- 3. Quality-check-only mode ----------------------------------------------
    return {**base, "status": "unavailable",
            "message": ("No AI model is connected yet. The photo was checked for quality only. "
                        "Train and export a model (see training/README.md) or set IMAGE_INFERENCE_URL "
                        "to enable full screening.")}
