import os
import sys
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg
import soundfile as sf
from pydub import AudioSegment

from constants import DURATION_IMAGE, DEFAULT_HEIGHT, DEFAULT_WIDTH

def get_best_h264_encoder(ffmpeg_exe: str) -> list[str]:
    """
    Tự động chọn encoder H.264 tối ưu theo phần cứng:
    - macOS (M4 Pro): h264_videotoolbox
    - Linux (Zorin + GTX 1660): h264_nvenc
    - Fallback: libx264 (CPU)
    """
    def _supports_encoder(enc_name: str) -> bool:
        try:
            # Kiểm tra danh sách encoder ffmpeg hỗ trợ
            res = subprocess.run(
                [ffmpeg_exe, "-hide_banner", "-encoders"],
                capture_output=True, text=True, timeout=5
            )
            if enc_name not in res.stdout:
                return False
            # Test nhanh 1 frame để chắc chắn driver/GPU thực sự chạy được (quan trọng trên Linux)
            test_cmd = [
                ffmpeg_exe, "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1",
                "-c:v", enc_name, "-f", "null", "-"
            ]
            test_res = subprocess.run(test_cmd, capture_output=True, timeout=5)
            return test_res.returncode == 0
        except Exception:
            return False

    # 1. Trên macOS (M4 Pro)
    if sys.platform == "darwin" and _supports_encoder("h264_videotoolbox"):
        print("Đang dùng encoder h264_videotoolbox")
        return [
            "-c:v", "h264_videotoolbox",
            "-q:v", "55",        # Chất lượng 1-100 (50-60 tương đương crf 26-28, rất gọn)
            "-pix_fmt", "yuv420p",
        ]

    # 2. Trên Linux (Zorin OS + GTX 1660)
    if sys.platform.startswith("linux") and _supports_encoder("h264_nvenc"):
        print("Đang dùng encoder h264_nvenc")
        return [
            "-c:v", "h264_nvenc",
            "-preset", "p2",     # p1 (nhanh nhất) đến p7 (đẹp nhất). p2/p3 rất hợp ảnh tĩnh
            "-rc", "vbr",
            "-cq", "28",         # Tương đương -crf 28 bên libx264
            "-pix_fmt", "yuv420p",
        ]

    # 3. Fallback về CPU nếu không có GPU / lỗi driver
    print("Đang dùng encoder libx264")
    return [
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-tune", "stillimage",
        "-crf", "26",
        "-pix_fmt", "yuv420p",
    ]

def _is_executable_file(path: str | None) -> bool:
    return bool(path) and os.path.isfile(path) and os.access(path, os.X_OK)

@lru_cache(maxsize=16)
def ffmpeg_has_subtitles_filter(ffmpeg_exe: str) -> bool:
    """Kiểm tra thực tế binary có filter 'subtitles' (libass) hay không."""
    if not _is_executable_file(ffmpeg_exe):
        return False
    try:
        res = subprocess.run(
            [ffmpeg_exe, "-hide_banner", "-filters"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
            check=False,
        )
        output = (res.stdout or "") + (res.stderr or "")
        for line in output.splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and parts[1] == "subtitles":
                return True
        return False
    except Exception:
        return False

def resolve_ffmpeg_exe(require_subtitles: bool = True) -> tuple[str, bool]:
    """
    Trả về (ffmpeg_exe, has_subtitles_filter).
    Ưu tiên bản có libass trên cả Linux và macOS; nếu require_subtitles=True
    nhưng không bản nào có 'subtitles', vẫn trả về binary khả dụng + False để fallback.
    """
    candidates: list[str] = []

    env_bin = os.environ.get("FFMPEG_BIN")
    if _is_executable_file(env_bin):
        candidates.append(os.path.abspath(env_bin))

    # Ứng viên ưu tiên trên macOS (Homebrew ffmpeg-full) & Linux (static build)
    if sys.platform == "darwin":
        static_candidates = [
            "/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg",  # Giữ lại nếu máy bạn/team thực sự có tap này
            "/opt/homebrew/bin/ffmpeg",                  # Homebrew chuẩn (Apple Silicon)
            "/usr/local/bin/ffmpeg",                     # Homebrew chuẩn (Intel Mac)
            os.path.expanduser("~/.local/ffmpeg-ass/ffmpeg"),
        ]
    elif sys.platform.startswith("linux"):
        static_candidates = [
            os.path.expanduser("~/.local/ffmpeg-ass/ffmpeg"),
            "/opt/ffmpeg-ass/ffmpeg",
            "/usr/local/bin/ffmpeg",
            "/usr/bin/ffmpeg",
        ]
    else:
        static_candidates = []

    for path in static_candidates:
        if _is_executable_file(path):
            candidates.append(path)

    which_ffmpeg = shutil.which("ffmpeg")
    if _is_executable_file(which_ffmpeg):
        candidates.append(which_ffmpeg)

    try:
        imageio_ffmpeg_bin = imageio_ffmpeg.get_ffmpeg_exe()
        if _is_executable_file(imageio_ffmpeg_bin):
            candidates.append(imageio_ffmpeg_bin)
    except Exception:
        pass

    # Khử trùng lặp giữ nguyên thứ tự ưu tiên
    unique_candidates = list(dict.fromkeys(candidates))
    if not unique_candidates:
        raise FileNotFoundError(
            "Không tìm thấy ffmpeg. Vui lòng cài ffmpeg vào PATH hoặc chạy: pip install imageio-ffmpeg"
        )

    if require_subtitles:
        for exe in unique_candidates:
            if ffmpeg_has_subtitles_filter(exe):
                return exe, True

    fallback_exe = unique_candidates[0]
    return fallback_exe, ffmpeg_has_subtitles_filter(fallback_exe)

def _escape_ffmpeg_subtitles_path(path: str) -> str:
    # Chuẩn hóa đường dẫn để tránh lỗi filter subtitles của FFmpeg trên Windows/Linux
    norm = os.path.abspath(path).replace("\\", "/")
    norm = norm.replace(":", "\\:").replace("'", "\\'")
    return norm

def get_audio_duration(audio_path: str) -> float:
    """
    Lấy chính xác tổng thời lượng của file WAV, MP3 hoặc audio phổ biến (tính bằng giây).
    Return: Thời lượng file audio (giây) hoặc 0.0 nếu không thể đọc được.
    """
    path = Path(audio_path)
    if not path.exists() or path.stat().st_size == 0:
        print(f"⚠️ File audio không tồn tại hoặc rỗng: {audio_path}")
        return 0.0
    ext = path.suffix.lower()
    try:
        # Đọc nhanh và chính xác trực tiếp với file WAV bằng soundfile
        if ext == ".wav":
            info = sf.info(str(path))
            return float(info.frames / info.samplerate) if info.samplerate > 0 else 0.0

        # Các định dạng khác (như .mp3) đọc qua pydub (dùng ffmpeg/ffprobe)
        seg = AudioSegment.from_file(str(path))
        return len(seg) / 1000.0
    except Exception as e:
        print(f"⚠️ Không thể đọc thời lượng file audio '{audio_path}': {e}")
        return 0.0

def seconds_to_ass_time(seconds: float) -> str:
    """Chuyển đổi giây thành định dạng thời gian của file ASS (H:MM:SS.cc)"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    centiseconds = int((seconds - int(seconds)) * 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centiseconds:02d}"

def generate_ass_from_segments(
    segments: list[dict],
    ass_output_path: str,
    pause_ms: int = 200,
):
    """Tạo file ASS dựa trên thời lượng thực tế của từng file audio thành phần và pause_ms khi ghép."""
    ass_header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,64,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,2,10,10,50,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    dialogue_lines = []
    current_time = 0.0
    pause_sec = max(0, int(pause_ms)) / 1000.0

    for seg in segments:
        raw_text = (seg.get("text") or "").strip()
        audio_path = seg.get("path")

        if not raw_text or not audio_path:
            continue

        segment_duration = get_audio_duration(audio_path)
        if segment_duration <= 0:
            continue

        # Cộng khoảng nghỉ silence giữa các segment giống merge_audio_files
        if dialogue_lines and pause_sec > 0:
            current_time += pause_sec

        lines_in_chunk = [line.strip() for line in raw_text.splitlines() if line.strip()]
        if not lines_in_chunk:
            current_time += segment_duration
            continue

        total_chars_in_chunk = sum(len(line) for line in lines_in_chunk)
        sec_per_char = (
            segment_duration / total_chars_in_chunk if total_chars_in_chunk > 0 else 0.0
        )

        for line in lines_in_chunk:
            line_duration = len(line) * sec_per_char
            if line_duration <= 0:
                continue

            words = line.split()
            if not words:
                current_time += line_duration
                continue

            line_start = current_time
            total_cs = max(len(words), int(round(line_duration * 100)))
            word_lengths = [max(1, len(w)) for w in words]
            sum_lens = sum(word_lengths)

            cs_list = [
                max(1, int(round(total_cs * (length / sum_lens))))
                for length in word_lengths
            ]
            diff_cs = total_cs - sum(cs_list)
            if diff_cs != 0:
                longest_idx = max(range(len(cs_list)), key=lambda i: cs_list[i])
                cs_list[longest_idx] = max(1, cs_list[longest_idx] + diff_cs)

            karaoke_text = " ".join(
                f"{{\\k{cs}}}{word}" for word, cs in zip(words, cs_list)
            )

            line_end = line_start + line_duration
            start_str = seconds_to_ass_time(line_start)
            end_str = seconds_to_ass_time(line_end)

            dialogue_line = (
                f"Dialogue: 0,{start_str},{end_str},Default,,0,0,0,,{karaoke_text}"
            )
            dialogue_lines.append(dialogue_line)

            current_time = line_end

    with open(ass_output_path, "w", encoding="utf-8") as f:
        f.write(ass_header + "\n".join(dialogue_lines))

    print(f"✅ Đã tạo file phụ đề ASS chuẩn xác từng mili-giây: {ass_output_path}")
    return True

def create_video_with_ass(
    audio_path: str,
    image_paths: list[str],
    ass_path: str | None,
    output_mp4_path: str,
    duration_per_image: int = DURATION_IMAGE,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    enable_subtitles: bool = True,
    crop_fill: bool = False,
    overlay_path: str | None = None,
    overlay_duration: float = 15.0,
    overlay_interval: float = 8.0,
) -> str | None:
    """
    Ghép danh sách Hình ảnh thành Video có phụ đề chạy theo giọng nói sử dụng FFMPEG
    """
    
    # Thêm đuôi file.mp4 nếu kiểm tra tên file Video không tồn tại đuôi file.mp4
    if not output_mp4_path.lower().endswith(".mp4"):
        output_mp4_path += ".mp4"

    use_subtitles = bool(enable_subtitles and ass_path and os.path.exists(ass_path))
    use_overlay = bool(overlay_path and os.path.exists(overlay_path))

    if not os.path.exists(audio_path) or not image_paths:
        print("❌ Lỗi: Thiếu file audio hoặc danh sách ảnh trống!")
        return None

    if enable_subtitles and (not ass_path or not os.path.exists(ass_path)):
        print("⚠️ Cảnh báo: Không tìm thấy file .ass, sẽ xuất video không có phụ đề.")

    valid_images = [img for img in image_paths if os.path.exists(img)]
    if not valid_images:
        print("❌ Lỗi: Không tìm thấy file hình ảnh hợp lệ trên ổ đĩa!")
        return None

    ffmpeg_exe, has_sub_filter = resolve_ffmpeg_exe(require_subtitles=use_subtitles)
    burn_subtitles = use_subtitles and has_sub_filter

    mode_label = "crop" if crop_fill else "pad"
    print(
        f"\n🎬 Đang render Video MP4 ({width}x{height}, {mode_label}, "
        f"sub={'BẬT' if burn_subtitles else 'TẮT'}, "
        f"overlay={'BẬT' if use_overlay else 'TẮT'}) với {len(valid_images)} ảnh: {output_mp4_path}..."
    )
    print(
        f"🔧 Dùng FFmpeg: {ffmpeg_exe} "
        f"(libass/subtitles={'CÓ' if has_sub_filter else 'KHÔNG'})"
    )

    if use_subtitles and not has_sub_filter:
        print(
            "⚠️ Không tìm thấy bản FFmpeg nào có filter 'subtitles'. "
            "Sẽ xuất video không burn cứng để tránh lỗi batch."
        )

    cmd = [ffmpeg_exe, "-y"]

    transition_duration = 1
    fps = 30
    n = len(valid_images)
    clip_len = duration_per_image + transition_duration

    # Input 0 .. n-1: các ảnh nền
    for img in valid_images:
        cmd.extend(["-loop", "1", "-t", str(clip_len), "-i", img])

    # Input n: file audio
    cmd.extend(["-i", audio_path])

    # Input n+1: ảnh overlay chữ trong suốt (1 chu kỳ = thời gian hiện + thời gian ẩn)
    overlay_idx = None
    cycle_duration = overlay_duration + overlay_interval
    if use_overlay:
        overlay_idx = n + 1
        cmd.extend(["-loop", "1", "-framerate", str(fps), "-i", overlay_path])

    filter_parts = []
    for i in range(n):
        if crop_fill:
            scale_crop = (
                f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height}:(iw-{width})/2:(ih-{height})/2"
            )
        else:
            scale_crop = (
                f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
            )
        filter_parts.append(f"[{i}:v]{scale_crop},setsar=1,fps={fps},format=yuv420p[v{i}]")

    if n == 1:
        video_filtered = "[v0]"
    else:
        current_stream = "[v0]"
        for i in range(1, n):
            offset = i * duration_per_image
            next_stream = f"[v{i}]"
            out_stream = f"[vx{i}]" if i < n - 1 else "[v_transition]"
            filter_parts.append(
                f"{current_stream}{next_stream}xfade=transition=fade:"
                f"duration={transition_duration}:offset={offset}{out_stream}"
            )
            current_stream = out_stream
        video_filtered = "[v_transition]"

    # Chèn lớp chữ overlay lặp vô hạn đến hết video
    if use_overlay and overlay_idx is not None:
        fade_dur = min(0.8, overlay_duration / 2.0)
        fade_out_start = overlay_duration - fade_dur
        c = f"{cycle_duration:.3f}"
        d = f"{fade_dur:.3f}"
        out_st = f"{fade_out_start:.3f}"
        ov_dur = f"{overlay_duration:.3f}"

        # Công thức alpha theo chu kỳ: fade in -> giữ -> fade out -> ẩn (0)
        alpha_expr = (
            f"alpha(X,Y)*if(lt(mod(T,{c}),{d}),mod(T,{c})/{d},"
            f"if(lt(mod(T,{c}),{out_st}),1,"
            f"if(lt(mod(T,{c}),{ov_dur}),({ov_dur}-mod(T,{c}))/{d},0)))"
        )

        filter_parts.append(
            f"[{overlay_idx}:v]scale={width}:{height},format=rgba,"
            f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='{alpha_expr}'[ov]"
        )
        filter_parts.append(
            f"{video_filtered}[ov]overlay=0:0:shortest=1[v_ov]"
        )
        video_filtered = "[v_ov]"

    if burn_subtitles:
        safe_ass = _escape_ffmpeg_subtitles_path(ass_path)
        filter_parts.append(
            f"{video_filtered}subtitles=filename='{safe_ass}',format=yuv420p[vfinal]"
        )
    else:
        filter_parts.append(f"{video_filtered}format=yuv420p[vfinal]")


    video_encoder_args = get_best_h264_encoder(ffmpeg_exe)

    cmd.extend([
        "-filter_complex", ";".join(filter_parts),
        "-map", "[vfinal]",
        "-map", f"{n}:a",
        *video_encoder_args,     # <-- Tự động chèn tham số GPU hoặc CPU
        "-r", "15",              # Ảnh tĩnh + sub thì 10-15 fps là quá mượt, giảm tải CPU lọc filter
        "-c:a", "aac",
        "-b:a", "96k",
        "-movflags", "+faststart",
        "-shortest",
        output_mp4_path,
    ])

    try:
        subprocess.run(
            cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        print(f"✅ Xuất video thành công: {output_mp4_path}")
        return output_mp4_path

    except subprocess.CalledProcessError as e:
        print("❌ Lỗi khi render Video bằng FFmpeg:")
        print(e.stderr[-2000:])
        return None