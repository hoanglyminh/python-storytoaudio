import os
import shutil
from pathlib import Path

# 1. Trỏ thư mục cache của Hugging Face về ./models/vieneu_local_model TRƯỚC KHI import
LOCAL_MODEL_DIR = Path("./models/vieneu_local_model").resolve()
LOCAL_MODEL_DIR.mkdir(parents=True, exist_ok=True)
os.environ["HF_HUB_CACHE"] = str(LOCAL_MODEL_DIR)

from huggingface_hub import snapshot_download
from vieneu import Vieneu

def _resolve_symlinks_in_snapshots(cache_dir: Path) -> None:
    """
    Chuyển toàn bộ symlink trong thư mục snapshots thành file vật lý thật
    để ONNX Runtime không báo lỗi 'External data path escapes model directory'.
    """
    for snapshot_dir in cache_dir.glob("models--*/snapshots/*"):
        if not snapshot_dir.is_dir():
            continue
        for item in snapshot_dir.rglob("*"):
            if item.is_symlink():
                real_file = item.resolve()
                if real_file.exists():
                    item.unlink()  # Xóa symlink
                    shutil.copy2(real_file, item)  # Copy file thật vào đúng vị trí

def get_local_vieneu(
    repo_id: str = "pnnbao-ump/VieNeu-TTS-v3-Turbo",
    codec_repo_id: str = "OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano",
) -> Vieneu:
    """
    Tự động kiểm tra, tải model về ./models/vieneu_local_model nếu chưa có,
    xử lý symlink cho ONNX Runtime và khởi tạo VieNeu-TTS.
    """
    print(f"📁 Đang kiểm tra/tải model tại: {LOCAL_MODEL_DIR}")

    # 1. Tải (hoặc lấy từ cache nếu đã có) cả backbone và codec
    snapshot_download(repo_id=repo_id, cache_dir=str(LOCAL_MODEL_DIR))
    snapshot_download(repo_id=codec_repo_id, cache_dir=str(LOCAL_MODEL_DIR))

    # 2. Biến symlink thành file thật để ONNX Runtime load được
    _resolve_symlinks_in_snapshots(LOCAL_MODEL_DIR)

    # 3. Khởi tạo VieNeu-TTS
    tts = Vieneu(
        backbone_repo=repo_id,
        codec_repo=codec_repo_id,
    )
    return tts

# ==========================================
# Chạy thử nghiệm
# ==========================================
if __name__ == "__main__":

    output_dir = Path("./voices")
    output_dir.mkdir(parents=True, exist_ok=True)

    list_voice_vieneu = [
        'Adam bựa',
        'Trúc Ly',
        'Thiện Minh',
        'Mai Anh',
        'Hải Đăng',
        'Thùy Dung',
        'Thiền Tâm Đức',
        'Ngọc Huyền',
        'Quang Sơn',
        'Ngọc Trân',
        'Minh Đức',
        'Phạm Tuyên',
        'Thái Sơn',
        'Xuân Vĩnh',
        'Thanh Bình',
        'Ngọc Linh',
        'Đoan Trang',
        'Thục Đoan'
    ]

    tts = get_local_vieneu()

    for voice in list_voice_vieneu:
        audio = tts.infer(
            text="Trời ơi haha, buồn cười chết mất thôi! [cười] Không thể tin nổi!",
            voice=voice,
        )
        output_path = output_dir / f"{voice}.wav"
        tts.save(audio, str(output_path))
        print(f"✅ Thành công! Đã xuất file âm thanh: {output_path}")