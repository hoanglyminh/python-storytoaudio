import os
import subprocess
import imageio_ffmpeg
import soundfile as sf

from pathlib import Path
from pydub import AudioSegment

from constants import DURATION_IMAGE, DEFAULT_HEIGHT, DEFAULT_WIDTH

def _escape_ffmpeg_subtitles_path(path: str) -> str:
    # Chuẩn hóa đường dẫn để tránh lỗi filter subtitles của FFmpeg trên Windows/Linux
    norm = os.path.abspath(path).replace("\\", "/")
    norm = norm.replace(":", "\\:").replace("'", "\\'")
    return norm

def get_audio_duration(audio_path: str) -> float:
    """
    Lấy chính xác tổng thời lượng của file WAV, MP3 hoặc audio phổ biến (tính bằng giây).
    Return: Thời lượng file audio (giây) hoặc 0.0 nếu không thể đọc tê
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

            total_chars_in_line = sum(len(w) for w in words)
            word_sec_per_char = (
                line_duration / total_chars_in_line if total_chars_in_line > 0 else 0.0
            )

            line_start = current_time
            total_cs = max(len(words), int(round(line_duration * 100)))
            word_lengths = [max(1, len(w)) for w in words]
            sum_lens = sum(word_lengths)

            cs_list = [max(1, int(round(total_cs * (length / sum_lens)))) for length in word_lengths]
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

def create_video_with_ass_old(
    audio_path: str, 
    image_paths: list[str], 
    ass_path: str, 
    output_mp4_path: str,
    duration_per_image: int = DURATION_IMAGE
) -> str | None:

    if not output_mp4_path.lower().endswith('.mp4'):
        output_mp4_path += '.mp4'

    # Kiểm tra file audio, ass và ít nhất 1 file ảnh tồn tại
    if not os.path.exists(audio_path) or not os.path.exists(ass_path) or not image_paths:
        print("❌ Lỗi: Thiếu file đầu vào hoặc danh sách ảnh trống!")
        return None

    valid_images = [img for img in image_paths if os.path.exists(img)]
    if not valid_images:
        print("❌ Lỗi: Không tìm thấy file hình ảnh hợp lệ trên ổ đĩa!")
        return None

    print(f"\n🎬 Đang render Video MP4 với {len(valid_images)} hình ảnh chuyển cảnh và phụ đề: {output_mp4_path}...")

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    # Xây dựng câu lệnh FFmpeg cho nhiều input ảnh
    cmd = [ffmpeg_exe, "-y"]
    
    # Thêm từng input ảnh vào lệnh
    for img in valid_images:
        cmd.extend(["-loop", "1", "-t", str(duration_per_image + 1), "-i", img])
    
    # Thêm input audio
    cmd.extend(["-i", audio_path])

    # Xây dựng filter_complex cho hiệu ứng chuyển cảnh (xfade) kết hợp gán phụ đề (.ass)
    # Ví dụ đơn giản nối chuỗi các ảnh với xfade, sau đó áp dụng subtitle ở cuối
    filter_parts = []
    n = len(valid_images)
    
    # Scale tất cả ảnh về cùng kích thước chuẩn (ví dụ: 1920x1080) và định dạng yuv420p
    for i in range(n):
        filter_parts.append(f"[{i}:v]scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30[v{i}]")

    # Nếu chỉ có 1 ảnh
    if n == 1:
        video_filtered = "[v0]"
    else:
        # Tạo chuỗi xfade chuyển cảnh giữa các ảnh (thời gian chuyển cảnh 1 giây)
        transition_duration = 1
        current_stream = "[v0]"
        offset = duration_per_image
        
        for i in range(1, n):
            next_stream = f"[v{i}]"
            out_stream = f"[vx{i}]" if i < n - 1 else "[v_transition]"
            filter_parts.append(f"{current_stream}{next_stream}xfade=transition=fade:duration={transition_duration}:offset={offset}{out_stream}")
            current_stream = out_stream
            offset += duration_per_image
        video_filtered = "[v_transition]"

    # Gắn thêm bộ lọc phụ đề .ass vào cuối chuỗi video sau khi chuyển cảnh
    filter_parts.append(f"{video_filtered}subtitles=filename='{ass_path}',format=yuv420p[vfinal]")

    filter_complex = ";".join(filter_parts)

    cmd.extend([
        "-filter_complex", filter_complex,
        "-map", "[vfinal]",
        "-map", f"{n}:a",  # Map file audio tương ứng vị trí cuối cùng
        "-c:v", "libx264",
        "-preset", "fast",
        "-b:v", "2M",
        "-maxrate", "2.5M",
        "-bufsize", "4M",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        output_mp4_path
    ])

    try:
        subprocess.run(
            cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        print(f"✅ Xuất video thành công với danh sách ảnh database: {output_mp4_path}")
        return output_mp4_path

    except subprocess.CalledProcessError as e:
        print(f"❌ Lỗi khi render Video bằng FFmpeg:")
        print(e.stderr)
        return None

def create_video_with_ass(
    audio_path: str,
    image_paths: list[str],
    ass_path: str | None,
    output_mp4_path: str,
    duration_per_image: int = DURATION_IMAGE,
    width: int = DEFAULT_HEIGHT,
    height: int = DEFAULT_WIDTH,
    enable_subtitles: bool = True,
    crop_fill: bool = False,
) -> str | None:
    if not output_mp4_path.lower().endswith(".mp4"):
        output_mp4_path += ".mp4"

    use_subtitles = bool(enable_subtitles and ass_path and os.path.exists(ass_path))

    if not os.path.exists(audio_path) or not image_paths:
        print("❌ Lỗi: Thiếu file audio hoặc danh sách ảnh trống!")
        return None

    if enable_subtitles and (not ass_path or not os.path.exists(ass_path)):
        print("⚠️ Cảnh báo: Không tìm thấy file .ass, sẽ xuất video không có phụ đề.")

    valid_images = [img for img in image_paths if os.path.exists(img)]
    if not valid_images:
        print("❌ Lỗi: Không tìm thấy file hình ảnh hợp lệ trên ổ đĩa!")
        return None

    mode_label = "crop" if crop_fill else "pad"
    print(
        f"\n🎬 Đang render Video MP4 ({width}x{height}, {mode_label}, "
        f"sub={'BẬT' if use_subtitles else 'TẮT'}) với {len(valid_images)} ảnh: {output_mp4_path}..."
    )

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [ffmpeg_exe, "-y"]

    transition_duration = 1
    n = len(valid_images)
    # Tổng thời lượng mỗi clip cần có để đủ cho hiệu ứng xfade
    clip_len = duration_per_image + transition_duration

    for img in valid_images:
        cmd.extend(["-loop", "1", "-t", str(clip_len), "-i", img])

    cmd.extend(["-i", audio_path])

    filter_parts = []
    for i in range(n):
        if crop_fill:
            # Phóng to đủ phủ kín khung rồi cắt phần dư ở giữa
            scale_crop = (
                f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height}:(iw-{width})/2:(ih-{height})/2"
            )
        else:
            # Giữ nguyên toàn bộ ảnh và đệm viền cho vừa khung
            scale_crop = (
                f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
            )
        filter_parts.append(f"[{i}:v]{scale_crop},setsar=1,fps=30[v{i}]")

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

    if use_subtitles:
        safe_ass = _escape_ffmpeg_subtitles_path(ass_path)
        filter_parts.append(
            f"{video_filtered}subtitles=filename='{safe_ass}',format=yuv420p[vfinal]"
        )
    else:
        filter_parts.append(f"{video_filtered}format=yuv420p[vfinal]")

    cmd.extend([
        "-filter_complex", ";".join(filter_parts),
        "-map", "[vfinal]",
        "-map", f"{n}:a",
        "-c:v", "libx264",
        "-preset", "fast",
        "-b:v", "3M" if max(width, height) <= 1350 else "4M",
        "-maxrate", "4.5M",
        "-bufsize", "6M",
        "-c:a", "aac",
        "-b:a", "192k",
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
        print(e.stderr)
        return None