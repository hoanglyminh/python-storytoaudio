import os
import shutil
from pathlib import Path

from constants import VIENEU_MODEL_DIR

# Thiết lập cache cục bộ cho VieNeu trước khi import huggingface_hub & vieneu
LOCAL_MODEL_DIR = Path(VIENEU_MODEL_DIR).resolve()
LOCAL_MODEL_DIR.mkdir(parents=True, exist_ok=True)
os.environ["HF_HUB_CACHE"] = str(LOCAL_MODEL_DIR)

from huggingface_hub import snapshot_download
from vieneu import Vieneu

def _resolve_symlinks_in_snapshots(cache_dir: Path) -> None:
    """Chuyển symlink thành file vật lý thật cho ONNX Runtime."""
    for snapshot_dir in cache_dir.glob("models--*/snapshots/*"):
        if not snapshot_dir.is_dir():
            continue
        for item in snapshot_dir.rglob("*"):
            if item.is_symlink():
                real_file = item.resolve()
                if real_file.exists():
                    item.unlink()
                    shutil.copy2(real_file, item)


def get_local_vieneu(
    repo_id: str = "pnnbao-ump/VieNeu-TTS-v3-Turbo",
    codec_repo_id: str = "OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano",
) -> Vieneu:
    """Khởi tạo và trả về model VieNeu-TTS local."""
    print(f"📁 Đang kiểm tra/tải model VieNeu tại: {LOCAL_MODEL_DIR}")

    snapshot_download(repo_id=repo_id, cache_dir=str(LOCAL_MODEL_DIR))
    snapshot_download(repo_id=codec_repo_id, cache_dir=str(LOCAL_MODEL_DIR))
    _resolve_symlinks_in_snapshots(LOCAL_MODEL_DIR)

    return Vieneu(
        backbone_repo=repo_id,
        codec_repo=codec_repo_id,
    )