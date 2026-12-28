import asyncio
import os
import re
import shutil

from huggingface_hub import snapshot_download
from pathlib import Path
from pydub import AudioSegment
from zerotts import ZeroTTS
from zerotts.chunking import chunk_text, clean_segment_punctuation, normalize_punctuation

from functions.video import generate_ass_from_segments
from constants import (
    TEXT_INTRO, TEXT_AD, TEXT_OUTTRO,
    ZEROTTS_MODEL_DIR, DEFAULT_VOICE_ZEROTTS
    )
def _prepare_chapter_state(wav_filename: str, ass_filename: str) -> bool:
    """
    Kiểm tra cặp file WAV/ASS hiện có.
    Trả về True nếu đã sẵn sàng cả 2 file (có thể bỏ qua tạo mới).
    """
    wav_exists = os.path.exists(wav_filename) and os.path.getsize(wav_filename) > 0
    ass_exists = os.path.exists(ass_filename) and os.path.getsize(ass_filename) > 0

    if not wav_exists and ass_exists:
        print("🧹 Phát hiện file WAV chưa có nhưng file ASS cũ còn sót lại. Đang dọn dẹp file ASS cũ...")
        try:
            os.remove(ass_filename)
        except Exception:
            pass
        return False

    if wav_exists and ass_exists:
        print(f"⚡ Phát hiện cả file WAV và ASS đã tồn tại: {wav_filename}, {ass_filename}. Bỏ qua bước tạo mới.")
        return True

    if wav_exists and not ass_exists:
        print("⚡ Đã có WAV nhưng thiếu file ASS. Làm mới lại từ đầu để khớp phụ đề...")
        try:
            os.remove(wav_filename)
        except Exception:
            pass

    return False

def _has_model_files(target_dir: Path) -> bool:
    """Kiểm tra thư mục model đã có dữ liệu thực tế chưa."""
    if not target_dir.exists() or not target_dir.is_dir():
        return False
    has_voices = (target_dir / "voices" / "index.json").exists()
    has_weights = (
        any(target_dir.rglob("*.onnx"))
        or any(target_dir.rglob("*.safetensors"))
        or any(target_dir.rglob("*.bin"))
    )
    return has_voices and has_weights

def _synthesize_zerotts_wav(tts: ZeroTTS, text: str, voice: str, target_wav: str) -> None:
    """
    Chạy ZeroTTS đồng bộ và ghi trực tiếp file .wav.
    """
    audio = tts.synthesize(text, voice=voice)
    tts.save_audio(audio, str(target_wav))

def download_model_zerotts(model_path: str, repo_id: str = "zeroweight-ai/ZeroTTS") -> str:
    """Download model ZeroTTS về model_path nếu chưa có."""
    target_dir = Path(model_path).resolve()

    if _has_model_files(target_dir):
        print(f"⚡ Đã có model ZeroTTS tại: {target_dir}")
        return str(target_dir)

    target_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_dir = target_dir.parent / f".{target_dir.name}.tmp_download"

    if staging_dir.exists():
        shutil.rmtree(staging_dir, ignore_errors=True)

    print(f"⬇️ Chưa có model tại '{target_dir}'. Đang tải từ '{repo_id}'...")
    try:
        snapshot_download(
            repo_id=repo_id,
            local_dir=str(staging_dir),
        )

        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)
        staging_dir.rename(target_dir)

        print(f"✅ Đã tải xong model ZeroTTS vào: {target_dir}")
        return str(target_dir)

    except Exception as err:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        raise RuntimeError(f"Lỗi tải model ZeroTTS về '{target_dir}': {err}") from err

def load_model_zerotts(model_name: str = "zerotts"):
    """Load model from local directory; tự tải nếu chưa có."""
    if not model_name:
        raise ValueError("Tên model không được để trống.")
    resolved_path = download_model_zerotts(ZEROTTS_MODEL_DIR)
    print(f"🧠 Đang nạp model ZeroTTS từ: {ZEROTTS_MODEL_DIR}")
    return ZeroTTS.from_pretrained(resolved_path)

def split_content_by_punctuation(text: str, max_chunk_sec: int = 15, min_chars: int = 10) -> list[str]:
    """
    Tách văn bản theo ..., ., ?, ! rồi khống chế độ dài bằng zerotts.chunking.
    Return một list các đoạn văn bản đã được chuẩn hóa
    """

    SENTENCE_SPLIT_PATTERN = re.compile(
        r"(?<!\d)(\.\.\.|…|[.?!]+)(?=\s|$|[\"”’»\)\]])"
    )

    cleaned = normalize_punctuation(text).strip()

    if not cleaned:
        return []

    raw_parts: list[str] = []
    last_idx = 0
    for match in SENTENCE_SPLIT_PATTERN.finditer(cleaned):
        end_pos = match.end()
        part = cleaned[last_idx:end_pos].strip()
        if part:
            raw_parts.append(part)
        last_idx = end_pos

    tail = cleaned[last_idx:].strip()
    if tail:
        raw_parts.append(tail)

    merged: list[str] = []
    for part in raw_parts:
        if merged and len(part) < min_chars:
            merged[-1] = f"{merged[-1]} {part}"
        else:
            merged.append(part)

    chunks: list[str] = []
    for sent in merged:
        for sub in chunk_text(sent, max_chunk_sec=max_chunk_sec):
            norm = clean_segment_punctuation(sub).strip()
            if norm:
                chunks.append(norm)
    return chunks

def merge_audio_files(
    audio_paths: list[str],
    output_path: str,
    export_format: str = "wav",
    pause_ms: int = 200,
    normalize_to_first: bool = True,
) -> str:
    """
    Ghép danh sách file WAV theo thứ tự thành một file đầu ra (mặc định WAV).
    Retruns: [str]
        đường dẫn file âm thanh mới
    """

    if not audio_paths:
        raise ValueError("Danh sách file âm thanh rỗng, không thể ghép.")

    for path in audio_paths:
        if not path or not os.path.exists(path):
            raise FileNotFoundError(f"Không tìm thấy file âm thanh: {path}")

    fmt = export_format.lower().lstrip(".")
    out_file = Path(output_path)
    if out_file.suffix.lower().lstrip(".") != fmt:
        out_file = out_file.with_suffix(f".{fmt}")

    if out_file.parent and str(out_file.parent) != ".":
        out_file.parent.mkdir(parents=True, exist_ok=True)

    segments: list[AudioSegment] = []
    target_rate: int | None = None
    target_channels: int | None = None
    target_width: int | None = None

    for idx, path in enumerate(audio_paths):
        seg = AudioSegment.from_file(path)

        if idx == 0 and normalize_to_first:
            target_rate = seg.frame_rate
            target_channels = seg.channels
            target_width = seg.sample_width

        if normalize_to_first and target_rate is not None:
            if seg.frame_rate != target_rate:
                seg = seg.set_frame_rate(target_rate)
            if seg.channels != target_channels:
                seg = seg.set_channels(target_channels)
            if seg.sample_width != target_width:
                seg = seg.set_sample_width(target_width)

        segments.append(seg)

    silence = (
        AudioSegment.silent(
            duration=pause_ms,
            frame_rate=target_rate or segments[0].frame_rate,
        )
        .set_channels(target_channels or segments[0].channels)
        .set_sample_width(target_width or segments[0].sample_width)
        if pause_ms > 0
        else None
    )

    combined = AudioSegment.empty()
    for i, seg in enumerate(segments):
        if i > 0 and silence is not None:
            combined += silence
        combined += seg

    combined.export(str(out_file), format=fmt)

    return str(out_file)

async def ensure_audio_file(
    text: str,
    filename: str,
    tts: ZeroTTS,
    voice: str = "huuduc",
    folder_data: str = "./output_audio",
) -> str | None:
    """
    Tạo file .wav bằng ZeroTTS nếu chưa có hoặc file rỗng.
    """

    os.makedirs(folder_data, exist_ok=True)

    wav_filename = str(Path(filename).with_suffix(".wav"))
    file_path = os.path.join(folder_data, wav_filename)
    temp_draft = f"{file_path}.tmp.wav"

    if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
        print(f"⏩ File '{wav_filename}' đã tồn tại. Bỏ qua bước tạo mới.")
        return file_path

    for attempt in range(1, 6):
        try:
            if os.path.exists(temp_draft):
                os.remove(temp_draft)

            print(f"🎙️ Đang tạo file WAV: {wav_filename}... (lần {attempt})")
            await asyncio.to_thread(_synthesize_zerotts_wav, tts, text, voice, temp_draft)

            if os.path.exists(temp_draft) and os.path.getsize(temp_draft) > 0:
                os.replace(temp_draft, file_path)
                print(f"✅ Đã lưu thành công: {wav_filename}")
                return file_path

            await asyncio.sleep(0.2)

        except Exception as err:
            print(f"  ⚠️ Lỗi tạo audio '{wav_filename}' (lần {attempt}) trong {attempt * 2}s: {err}")
            if os.path.exists(temp_draft):
                os.remove(temp_draft)
            await asyncio.sleep(attempt * 0.5)

    print(f"❌ Không thể tạo file audio: {wav_filename}")
    return None

async def build_chapter_segments(
    story_name:str,
    chapter_name: str,
    chunks: list[str],
    tts: ZeroTTS,
    voice: str,
    temp_dir: str,
    ad_interval: int,
    audio_dir: str,
    text_intro: str = TEXT_INTRO,
    default_intro_file: str = "intro.wav",
    text_ad: str = TEXT_AD,
    default_ad_file: str = "ad.wav",
    text_outtro: str = TEXT_OUTTRO,
    default_outtro_file: str = "outtro.wav",
    prefix: str = "",
) -> tuple[list[str], list[dict]] | None:
    """
    Sinh toàn bộ audio WAV thành phần và trả về (temp_files, segments) hoặc None nếu lỗi.
    """
    temp_files: list[str] = []
    segments: list[dict] = []

    if text_intro:
        intro_file = await ensure_audio_file(
            text=text_intro,
            filename=default_intro_file,
            tts=tts,
            voice=voice,
            folder_data=audio_dir,
        )
        if intro_file:
            temp_files.append(intro_file)
            segments.append({"text": text_intro, "path": intro_file})

    ad_file = None
    if text_ad:
        ad_file = await ensure_audio_file(
            text=text_ad,
            filename=default_ad_file,
            tts=tts,
            voice=voice,
            folder_data=audio_dir,
        )

    outtro_file = None
    if text_outtro:
        outtro_file = await ensure_audio_file(
            text=text_outtro,
            filename=default_outtro_file,
            tts=tts,
            voice=voice,
            folder_data=audio_dir,
        )

    if prefix == "short":
        chapter_title_text = f"Review truyện {story_name} - {chapter_name}"
    else:
        chapter_title_text = f"Truyện {story_name} - {chapter_name}"

    chapter_title_wav = await ensure_audio_file(
        text=chapter_title_text,
        filename="00_chapter_title.wav",
        tts=tts,
        voice=voice,
        folder_data=temp_dir,
    )
    if not chapter_title_wav:
        print("\n❌ Lỗi khi tạo audio tên chương!")
        return None

    temp_files.append(chapter_title_wav)
    segments.append({"text": chapter_title_text, "path": chapter_title_wav})
    await asyncio.sleep(0.2)

    for idx, chunk in enumerate(chunks):
        clean_chunk = chunk.strip()
        if not clean_chunk:
            continue

        chunk_filename = f"part_{idx + 1:04d}.wav"
        print(f"  -> Processing chunk {idx + 1}/{len(chunks)} ({len(clean_chunk)} chars): {clean_chunk}")

        audio_path = await ensure_audio_file(
            text=clean_chunk,
            filename=chunk_filename,
            tts=tts,
            voice=voice,
            folder_data=temp_dir,
        )
        if not audio_path:
            print(f"\n❌ Bị ngắt kết nối ở đoạn {idx + 1}.")
            return None

        temp_files.append(audio_path)
        segments.append({"text": clean_chunk, "path": audio_path})

        if ad_interval > 0 and (idx + 1) % ad_interval == 0 and ad_file:
            temp_files.append(ad_file)
            segments.append({"text": text_ad, "path": ad_file})

        await asyncio.sleep(0.2)

    if outtro_file:
        temp_files.append(outtro_file)
        segments.append({"text": text_outtro, "path": outtro_file})

    return temp_files, segments

async def convert_to_audio(
    story_name: str,
    chapter_name: str,
    content: str,
    tts: ZeroTTS,
    ad_interval: int = 5,
    audio_dir: str = "./audio_assets",
    text_intro: str = TEXT_INTRO,
    default_intro_file: str = "intro.wav",
    text_ad: str = TEXT_AD,
    default_ad_file: str = "ad.wav",
    text_outtro: str = TEXT_OUTTRO,
    default_outtro_file: str = "outtro.wav",
    create_subtitle: bool = True,
    prefix: str = "",
) -> tuple[str, str] | None:
    
    """
    Điều phối chuyển nội dung chương truyện thành file WAV và phụ đề ASS bằng ZeroTTS.
    """
    
    wav_filename = f"{chapter_name}.wav"
    ass_filename = f"{chapter_name}.ass"

    # Kiểm tra xem file WAV đã tồn tại và có kích thước lớn hơn 0
    if _prepare_chapter_state(wav_filename, ass_filename):
        return wav_filename, ass_filename

    chunks = split_content_by_punctuation(content)
    if not chunks:
        print("❌ Lỗi: Nội dung chương trống hoặc không thể chia nhỏ chunks!")
        return None

    voice = "huuduc"

    temp_dir = f"temp_{chapter_name}"
    os.makedirs(temp_dir, exist_ok=True)
    print(f"\n🎙️ Bắt đầu xử lý chương từ đầu: {chapter_name}... {len(content)}")

    try:
        built = await build_chapter_segments(
            story_name=story_name,
            chapter_name=chapter_name,
            chunks=chunks,
            tts=tts,
            voice=voice,
            temp_dir=temp_dir,
            ad_interval=ad_interval,
            audio_dir=audio_dir,
            text_intro=text_intro,
            default_intro_file=default_intro_file,
            text_ad=text_ad,
            default_ad_file=default_ad_file,
            text_outtro=text_outtro,
            default_outtro_file=default_outtro_file,
            prefix=prefix,
        )
        if not built:
            return None

        temp_files, segments = built

        print(f"\n🧩 Đang nối các file âm thanh thành: {wav_filename}...")
        merge_audio_files(temp_files, wav_filename, export_format="wav")

        if os.path.exists(wav_filename) and os.path.getsize(wav_filename) > 0:
            print(f"✅ ĐÃ TẠO THÀNH CÔNG WAV: {wav_filename}\n")

            if create_subtitle and ass_filename:
                print(f"📝 Đang tiến hành tạo file phụ đề karaoke chuẩn xác: {ass_filename}")
                generate_ass_from_segments(segments, ass_filename)

            shutil.rmtree(temp_dir, ignore_errors=True)
            return wav_filename, ass_filename

        raise RuntimeError("File WAV tổng hợp bị rỗng!")

    except Exception as e:
        print(f"❌ XẢY RA LỖI KHI XỬ LÝ CHƯƠNG: {e}")
        if os.path.exists(wav_filename):
            os.remove(wav_filename)
        return None