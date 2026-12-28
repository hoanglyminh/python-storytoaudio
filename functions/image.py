import os
import torch
import json

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from diffusers import StableDiffusionXLPipeline
from constants import LOCAL_MODEL_IMAGE_PATH, DEFAULT_HEIGHT, DEFAULT_WIDTH, IMAGES_DIR, OUTPUT_DIR, FONT_DIR

from functions.ai_ollama import generate_prompts_image
from functions.database import save_scene_to_db, count_total_row

def download_model_image():
    # Tải model Playground v2.5
    print("⏳ Đang tải model Playground v2.5 từ Hugging Face về máy...")
    pipe = StableDiffusionXLPipeline.from_pretrained(
        "playgroundai/playground-v2.5-1024px-aesthetic",
        torch_dtype=torch.float16,
        use_safetensors=True,
    )
    pipe.save_pretrained(LOCAL_MODEL_IMAGE_PATH)

def load_sdxl_pipeline():
    # Nạp model SDXL từ ổ đĩa cục bộ nếu chưa có thì download về
    model_index_file = os.path.join(LOCAL_MODEL_IMAGE_PATH, "model_index.json")
    if not os.path.exists(LOCAL_MODEL_IMAGE_PATH) or not os.path.exists(model_index_file):
        download_model_image()
    pipe = StableDiffusionXLPipeline.from_pretrained(
        LOCAL_MODEL_IMAGE_PATH,
        torch_dtype=torch.float16,
        use_safetensors=True,
        local_files_only=True,  # Chỉ nạp từ ổ đĩa, không kết nối internet
    ).to("mps")
    return pipe

def generate_chapter_image(content: str, story_id: int, chapter_id: int) -> str | None:
    """
        Đọc truyện bằng Ollama, tạo prompt và vẽ ảnh bằng SDXL
    """
    try:
        # Tạo prompt SDXL từ nội dung chương truyện bằng Ollama
        scene_prompt = generate_prompts_image(content)
        if not scene_prompt or "sdxl_prompt" not in scene_prompt:
            raise Exception("TẠO PROMPT THẤT BẠI từ nội dung chương.")

        # Tạo đường dẫn lưu ảnh
        scene_type = scene_prompt.get("scene_type", "scene")
        safe_scene_type = scene_type if scene_type else "scene"
        base_file_name = f"{safe_scene_type}_{story_id}_{chapter_id}"
        destination_path = os.path.join(IMAGES_DIR, f"{base_file_name}.jpg")
        counter = 1
        while os.path.exists(destination_path):
            destination_path = os.path.join(IMAGES_DIR, f"{base_file_name}_{counter}.jpg")
            counter += 1
        
        # Tạo Ảnh bằng SDXL với prompt đã tạo
        print(f"🖼️ Tạo ảnh với SDXL prompt: {scene_prompt["sdxl_prompt"]}")
        pipe = load_sdxl_pipeline()
        negative_prompt = (
            "human, person, man, woman, child, character, cultivator, protagonist, crowd, body, face, "
            "hands, limbs, feet, fingers, silhouette, statue, clothing, creature, monster, beast, animal, "
            "low quality, worst quality, blurry, draft, watermark, signature, text, logo, "
            "out of frame, cropped, distorted, jpeg artifacts, bad anatomy, "
            "2d, cartoon, anime, illustration, sketch"
        )
        image = pipe(
            prompt=scene_prompt["sdxl_prompt"],
            negative_prompt=negative_prompt,
            height=DEFAULT_HEIGHT,
            width=DEFAULT_WIDTH,
            num_inference_steps=8,
            guidance_scale=1.5,
        ).images[0]

        # Lưu Ảnh
        image.save(destination_path)
        if os.path.exists(destination_path):
            print(f"✅ ĐÃ TẠO ẢNH THÀNH CÔNG: {destination_path}")
            # Lưu thông tin ảnh vào cơ sở dữ liệu
            output_image_path = save_scene_to_db(
                destination_path, 
                scene_prompt.get("scene_type", "scene"),
                story_id,
                chapter_id
            )
            # In số lượng dòng hiện tại
            count_total_row(table="scenes",args_where=["story_id != ''","chapter_id != ''"])
            return output_image_path
        else:
            raise Exception("TẠO ẢNH THẤT BẠI.")
    except Exception as e:
        print(f"❌ XẢY RA LỖI KHI TẠO ẢNH: {e}")
        return None

def generate_images_from_json(json_path: str = "cooking_steps.json", output_dir: str = "cooking_images"):
    """
        Đọc file json và tạo Hình ảnh từ sdxl_prompt
        Parameters:
            json_path: đường dẫn đến file JSON chứa các hành động
            output_dir: đường dẫn đến thư mục để lưu ảnh
    """
    if not os.path.exists(json_path):
        print(f"❌ Không tìm thấy file {json_path}. Vui lòng chạy bước tạo prompt trước!")
        return

    # Đọc dữ liệu từ file JSON
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    actions = data.get("actions", [])
    if not actions:
        print("⚠️ File JSON không có hành động nào.")
        return

    os.makedirs(output_dir, exist_ok=True)

    print("🎨 Đang tải mô hình SDXL vào GPU...")
    pipe = load_sdxl_pipeline()

    negative_prompt = (
        "cartoon, anime, illustration, 3d render, blurry, deformed hands, "
        "extra fingers, mutated hands, bad anatomy, low resolution, watermark, text, logo"
    )

    for item in actions:
        step_num = item["step_number"]
        slug = item["action_slug"]
        prompt = item["sdxl_prompt"]

        print(f"\n----------------------------------------")
        print(f"🖼️ Đang vẽ [Bước {step_num}]: {slug}")
        print(f"📝 Prompt: {prompt}")

        image = pipe(
            prompt=prompt,
            negative_prompt=negative_prompt,
            num_inference_steps=30,
            guidance_scale=7.5,
            width=900,
            height=900
        ).images[0]

        file_path = os.path.join(output_dir, f"step_{step_num}_{slug}.png")
        image.save(file_path)
        print(f"💾 Đã lưu ảnh tại: {file_path}")

    print("\n🎉 Hoàn tất quá trình vẽ toàn bộ các bước nấu ăn!")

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