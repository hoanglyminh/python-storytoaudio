
from functions.audio_vieneu_tts import get_local_vieneu
from pathlib import Path


# ==========================================
# Chạy thử nghiệm
# ==========================================
if __name__ == "__main__":

    output_dir = Path("./demo")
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