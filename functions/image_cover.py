from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from constants import DEFAULT_HEIGHT, DEFAULT_WIDTH, IMAGES_DIR, OUTPUT_DIR, FONT_DIR

def truncate_text(text: str, max_chars: int) -> str:
    """Cắt ngắn văn bản theo số ký tự tối đa nhưng không cắt ngang giữa một từ."""
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return text
    cut = text[: max(0, max_chars - 3)].rsplit(" ", 1)[0]
    return (cut if cut else text[: max(0, max_chars - 3)]) + "..."

def wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    stroke_width: int = 0,
) -> list[str]:
    """Tự động chia dòng sao cho không vượt quá max_width."""
    words = text.split()
    lines = []
    current_line = ""

    for word in words:
        test_line = f"{current_line} {word}".strip()
        bbox = draw.textbbox((0, 0), test_line, font=font, stroke_width=stroke_width)
        if (bbox[2] - bbox[0]) <= max_width or not current_line:
            current_line = test_line
        else:
            lines.append(current_line)
            current_line = word

    if current_line:
        lines.append(current_line)
    return lines

def fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_path: str,
    initial_size: int,
    max_width: int,
    max_lines: int = 2,
    min_size: int = 22,
    stroke_width: int = 0,
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """Tự động giảm cỡ chữ dần cho đến khi vừa gọn trong max_lines và max_width."""
    size = initial_size
    while size >= min_size:
        font = ImageFont.truetype(font_path, size=size)
        lines = wrap_text(draw, text, font, max_width, stroke_width=stroke_width)
        all_fit = all(
            (draw.textbbox((0, 0), line, font=font, stroke_width=stroke_width)[2]
             - draw.textbbox((0, 0), line, font=font, stroke_width=stroke_width)[0]) <= max_width
            for line in lines
        )
        if len(lines) <= max_lines and all_fit:
            return font, lines
        size -= 2

    # Trường hợp vẫn quá dài ở cỡ nhỏ nhất
    font = ImageFont.truetype(font_path, size=min_size)
    lines = wrap_text(draw, text, font, max_width, stroke_width=stroke_width)
    return font, lines[:max_lines]

def create_transparent_overlay(
    file_name="title_overlay.png",
    orientation="landscape",  # "landscape" (ngang) hoặc "portrait" (đứng)
    title="HÀNH TRÌNH HUYỀN THOẠI",
    chapter="CHƯƠNG 1: Bắt Đầu Từ Bóng Đêm",
    font_title_name="PlayfairDisplay-Bold.ttf",
    font_text_name="BeVietnamPro-SemiBold.ttf",
):

    font_dir = Path(FONT_DIR)

    if not font_dir.is_dir():
        print(f"[LỖI] Không tìm thấy thư mục font: {font_dir.resolve()}")
        return False
    
    title_font_file = font_dir / font_title_name
    text_font_file = font_dir / font_text_name

    if not title_font_file.is_file():
        print(f"[LỖI] Không tìm thấy file font tiêu đề: {title_font_file.resolve()}")
        return False

    if not text_font_file.is_file():
        print(f"[LỖI] Không tìm thấy file font tên chương: {text_font_file.resolve()}")
        return False

    font_title_path = str(title_font_file)
    font_text_path = str(text_font_file)

    if orientation == "portrait":
        w, h = DEFAULT_HEIGHT, DEFAULT_WIDTH  # (768, 1344) - dạng đứng
        init_title_size = int(w * 0.072)
        init_chap_size = int(w * 0.042)
        title_y = int(h * 0.34)
        max_title_chars = 36
        max_chap_chars = 35
    else:
        w, h = DEFAULT_WIDTH, DEFAULT_HEIGHT  # (1344, 768) - dạng ngang
        init_title_size = int(w * 0.055)
        init_chap_size = int(w * 0.032)
        title_y = int(h * 0.34)
        max_title_chars = 55
        max_chap_chars = 45

    # 1. Cắt ngắn tiêu đề và tên chương về giới hạn đẹp nhất
    title = truncate_text(title, max_title_chars)
    chapter = truncate_text(chapter, max_chap_chars)

    # Tạo canvas hoàn toàn trong suốt
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 2. Tự động wrap + giảm cỡ chữ cho tiêu đề (tối đa 2 dòng)
    title_max_w = int(w * 0.85)
    title_stroke = 4
    font_title, title_lines = fit_text(
        draw,
        title,
        font_title_path,
        initial_size=init_title_size,
        max_width=title_max_w,
        max_lines=2,
        min_size=28,
        stroke_width=title_stroke,
    )

    # Vẽ các dòng tiêu đề căn giữa
    curr_y = title_y
    title_line_gap = 12
    for line in title_lines:
        bbox = draw.textbbox((0, 0), line, font=font_title, stroke_width=title_stroke)
        lw = bbox[2] - bbox[0]
        lh = bbox[3] - bbox[1]
        draw.text(
            ((w - lw) // 2, curr_y),
            line,
            font=font_title,
            fill=(245, 208, 122, 255),
            stroke_width=title_stroke,
            stroke_fill=(0, 0, 0, 230),
        )
        curr_y += lh + title_line_gap

    # 3. Tự động wrap + giảm cỡ chữ cho tên chương (tối đa 2 dòng)
    pad_x, pad_y = 32, 16
    chap_max_w = int(w * 0.80) - pad_x * 2
    font_chap, chap_lines = fit_text(
        draw,
        chapter,
        font_text_path,
        initial_size=init_chap_size,
        max_width=chap_max_w,
        max_lines=2,
        min_size=20,
    )

    # Tính kích thước hộp nền mờ theo số dòng thực tế
    chap_line_gap = 8
    line_metrics = []
    max_line_w = 0
    total_chap_h = 0
    for i, line in enumerate(chap_lines):
        bbox = draw.textbbox((0, 0), line, font=font_chap)
        lw = bbox[2] - bbox[0]
        lh = bbox[3] - bbox[1]
        line_metrics.append((line, lw, lh))
        max_line_w = max(max_line_w, lw)
        total_chap_h += lh + (chap_line_gap if i < len(chap_lines) - 1 else 0)

    box_w = max_line_w + pad_x * 2
    box_h = total_chap_h + pad_y * 2
    box_x1 = (w - box_w) // 2
    box_y1 = curr_y + 20
    box_x2 = box_x1 + box_w
    box_y2 = box_y1 + box_h

    draw.rounded_rectangle(
        [box_x1, box_y1, box_x2, box_y2],
        radius=12,
        fill=(10, 15, 28, 190),
        outline=(218, 178, 92, 230),
        width=3,
    )

    # Vẽ các dòng tên chương căn giữa bên trong hộp
    text_y = box_y1 + pad_y - 2
    for line, lw, lh in line_metrics:
        draw.text(
            ((w - lw) // 2, text_y),
            line,
            font=font_chap,
            fill=(255, 255, 255, 255),
        )
        text_y += lh + chap_line_gap

    output_dir = Path(OUTPUT_DIR)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / file_name
    
    img.save(output_path, "PNG")

    print(f"Đã xuất lớp chữ ({orientation} {w}x{h}): {output_path}")

    return output_path