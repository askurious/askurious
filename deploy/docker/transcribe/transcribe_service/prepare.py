"""Explicit online preparation, never invoked by the runtime service.

Writes the model volume: the two transcription models as GGUF files made here from Cohere's official weights (no GGUF
of others), and the diarization model pyannote Community-1 from files its user downloaded with their own account.
Every source file is checked against its SHA-256 before it is used; manifest.json lists the hash of every file of
the volume, which the service checks at each start (integrity.py)."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .settings import LANGUAGES

COMMUNITY_REVISION = "3533c8cf8e369892e6b79ff1bf80f7b0286a54ee"
COMMUNITY_SHA256 = {
    "config.yaml": "5ce2bfa9a938dc132cec1172592d65173cbb8f444ea1e4133f10f9391de155be",
    "embedding/pytorch_model.bin": "6f10ff60898a1d185fa22e1d11e0bfa8a92efec811f11bca48cb8cafebefd929",
    "plda/plda.npz": "9b77bcd840692710dd3496f62ecfeed8d8e5f002fd991b785079b244eab7d255",
    "plda/xvec_transform.npz": "325f1ce8e48f7e55e9c8aa47e05d2766b7c48c4b25b8de8dd751e7a4cc5fbe8f",
    "segmentation/pytorch_model.bin": "7ad24338d844fb95985486eb1a464e32d229f6d7a03c9abe60f978bacf3f816e",
}

# Cohere Transcribe 2 and its Nano sibling (Apache 2.0, ungated) at fixed revisions, with the files the converter of
# CrispASR reads (generation_config.json for the longest output; no code of the repository runs: no trust_remote_code, the converter only reads the weights).
MODELS = {
    "cohere-2b": {
        "repo": "CohereLabs/cohere-transcribe-2.0", "revision": "e317dfd3fbb332e2478a9d8f6672a5a73731ce6b",
        "sha256": {"config.json": "ef82fbeab78cb16d616784ca68a0b718c1fefde75bb22de1703fb7a9fa006a68",
                   "processor_config.json": "c6b8badb39b4621af0348edf9c2fca088ff178d8b6e664933c5023ced493b773",
                   "generation_config.json": "66f1c7bee7c16a0ec29b660a9c178693aa3aebc527b5b49491eae5485f947bf4",
                   "tokenizer.json": "e1d0e811976d86979b8d4320d26b52c626b45588b1d9bb39846613bdb054fee5",
                   "model.safetensors": "fa297096a0ca09110b7d21c89a8987ed5e8bfbd377809221dd45f0da11319e30"}},
    "cohere-nano": {
        "repo": "CohereLabs/cohere-transcribe-2.0-nano", "revision": "bb5db01cc62986c11ea68c7e141ca95a262cc35b",
        "sha256": {"config.json": "257e3681520efc671c34dc065cb04efdb93cb0688ace7654ea2662e5ee506d95",
                   "processor_config.json": "c6b8badb39b4621af0348edf9c2fca088ff178d8b6e664933c5023ced493b773",
                   "generation_config.json": "66f1c7bee7c16a0ec29b660a9c178693aa3aebc527b5b49491eae5485f947bf4",
                   "tokenizer.json": "e1d0e811976d86979b8d4320d26b52c626b45588b1d9bb39846613bdb054fee5",
                   "model.safetensors": "4b59b6cec716eb988ac7e2e519293d42c5ddd6c615f58914849508f6d2bedc14"}},
}
# measured 2026-12-12: Q8_0 gives the same words as the full model (FLEURS de 2.52 %), at 4.4 GB instead of 9-14 GB
QUANTIZATION = "q8_0"
LICENCES = {"cohere-2b": "Apache-2.0 (Cohere)", "cohere-nano": "Apache-2.0 (Cohere)",
            "pyannote": "CC-BY-4.0 (pyannoteAI)"}
CRISPASR = Path(os.environ.get("CRISPASR_BIN", "/opt/crispasr/bin")).parent


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def verify(folder, expected, what):
    for name, want in expected.items():
        if sha256(folder / name) != want:
            raise ValueError(f"Unexpected file of {what}: {name}")


def verify_community(folder):
    try:
        verify(folder, COMMUNITY_SHA256, "Community-1")
    except ValueError as error:
        raise ValueError(f"{error}; expected revision {COMMUNITY_REVISION}") from None


def flat_config(config):
    """The model's config.json in the keys the converter of CrispASR v0.8.57 reads: since its release in transformers
    the alignment heads sit in a nested alignment_head_config under other names. Only keys are added; the weights stay
    as they are (measured 2026-12-12: the same words and timestamps as the model in transformers)."""
    head = config.get("alignment_head_config")
    if not head:
        return config
    return {**config, "word_timestamp_layer": head["word_timestamp_layer"],
            "word_timestamp_vocab_size": head["vocab_size"], "word_boundary_layer": head["word_boundary_layer"],
            "word_boundary_hidden_size": head["hidden_size"], "word_boundary_kernel_size": head["kernel_size"],
            "word_boundary_dilations": head["word_boundary_dilations"]}


def convert(name, spec, root, work):
    """One model: download its files at the fixed revision, check them, convert to GGUF (F16) and quantize. Returns
    the file name of the GGUF in root."""
    from huggingface_hub import snapshot_download

    source = work / name / "source"
    snapshot_download(spec["repo"], revision=spec["revision"], local_dir=str(source), allow_patterns=list(spec["sha256"]))
    verify(source, spec["sha256"], spec["repo"])
    flat = work / name / "flat"
    flat.mkdir(parents=True, exist_ok=True)
    for file in spec["sha256"]:
        if file != "config.json":
            shutil.move(str(source / file), flat / file)
    config = json.loads((source / "config.json").read_text(encoding="utf-8"))
    (flat / "config.json").write_text(json.dumps(flat_config(config), indent=1), encoding="utf-8")
    f16 = work / name / "f16.gguf"
    subprocess.run([sys.executable, str(CRISPASR / "convert-cohere-asr-v2-to-gguf.py"), "--model-dir", str(flat),
                    "--output", str(f16)], check=True)
    shutil.rmtree(flat)
    target = f"{name}-{QUANTIZATION}.gguf"
    subprocess.run([str(CRISPASR / "bin" / "crispasr-quantize"), str(f16), str(root / target), QUANTIZATION],
                   check=True, stdout=subprocess.DEVNULL)
    f16.unlink()
    return target


def copy_community(source, root):
    for name in COMMUNITY_SHA256:
        path = source / name
        if not path.is_file():
            raise FileNotFoundError(f"Missing authorised Community-1 file: {name}")
        destination = root / "pyannote" / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
    import yaml

    config = yaml.safe_load((root / "pyannote" / "config.yaml").read_text())
    if config["pipeline"]["name"] != "pyannote.audio.pipelines.SpeakerDiarization":
        raise ValueError("Expected the Community-1 diarization pipeline")
    config["pipeline"]["params"].update(segmentation_batch_size=1, embedding_batch_size=1)
    (root / "pyannote" / "config-runtime.yaml").write_text(yaml.safe_dump(config))


def hashes(root):
    """SHA-256 of every file of the volume, so the prepared models can be reviewed before they are switched on."""
    return {str(path.relative_to(root)).replace("\\", "/"): sha256(path) for path in sorted(root.rglob("*"))
            if path.is_file() and path.name not in ("manifest.json", "manifest.tmp") and ".cache" not in path.parts}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pyannote-dir", type=Path, required=True, help="Previously downloaded, authorised Community-1 files")
    parser.add_argument("--destination", type=Path, default=Path("/models"))
    args = parser.parse_args()
    verify_community(args.pyannote_dir)
    root = args.destination.resolve()
    root.mkdir(parents=True, exist_ok=True)
    if any(path.name != ".cache" for path in root.iterdir()):
        raise SystemExit(f"{root} is not empty: prepare into a new folder (the service refuses files of other models)")
    os.environ.update(HF_HUB_OFFLINE="0", HF_HUB_DISABLE_XET="1", HF_HUB_DISABLE_TELEMETRY="1")
    work = root / ".cache" / "prepare"  # left out of the hashes and the check at start; removed at the end
    models = {name: convert(name, spec, root, work) for name, spec in MODELS.items()}
    copy_community(args.pyannote_dir, root)
    shutil.rmtree(root / ".cache", ignore_errors=True)
    manifest = {"models": models, "quantization": QUANTIZATION,
                "revisions": {name: spec["revision"] for name, spec in MODELS.items()},
                "repositories": {name: spec["repo"] for name, spec in MODELS.items()},
                "source_sha256": {name: spec["sha256"] for name, spec in MODELS.items()},
                "crispasr": (CRISPASR / "VERSION").read_text().strip(),
                "languages": list(LANGUAGES),
                "sha256": hashes(root), "community_revision": COMMUNITY_REVISION, "licences": LICENCES}
    temporary = root / "manifest.tmp"
    temporary.write_text(json.dumps(manifest, indent=2))
    temporary.replace(root / "manifest.json")
    print("Prepared the local models; no Hugging Face token stored.")


if __name__ == "__main__":
    main()
