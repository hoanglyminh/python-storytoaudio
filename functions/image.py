import gc
import os
import torch
import json
import time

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
    )

    # 1. Cắt nhỏ phép tính attention
    pipe.enable_attention_slicing(slice_size="auto")

    # 2. Bật VAE tiling & slicing qua pipe.vae (tương thích mọi phiên bản diffusers)
    if hasattr(pipe, "enable_vae_tiling"):
        pipe.enable_vae_tiling()
    elif hasattr(pipe, "vae") and hasattr(pipe.vae, "enable_tiling"):
        pipe.vae.enable_tiling()

    if hasattr(pipe, "enable_vae_slicing"):
        pipe.enable_vae_slicing()
    elif hasattr(pipe, "vae") and hasattr(pipe.vae, "enable_slicing"):
        pipe.vae.enable_slicing()

    # 3. Đưa lên GPU Apple Silicon
    pipe = pipe.to("mps")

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
        print(f"\n🖼️ Tạo ảnh với SDXL prompt: {scene_prompt["sdxl_prompt"]}\n\n")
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

def generate_dish_image(
    sdxl_prompt: str,
    width: int = 896,
    height: int = 896,
    num_inference_steps: int = 28,
    guidance_scale: float = 7.5,
    pipe=None,
    output_path: str | None = None,
) -> str:
    """Sinh ảnh món ăn bằng SDXL tối ưu bộ nhớ cho Apple Silicon MPS."""
    owns_pipe = False
    if pipe is None:
        pipe = load_sdxl_pipeline()
        owns_pipe = True

    # Đảm bảo kích thước luôn chia hết cho 8 (bắt buộc với SDXL)
    width = (width // 8) * 8
    height = (height // 8) * 8

    if not output_path:
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        output_path = os.path.join(OUTPUT_DIR, f"dish_{int(time.time())}.png")

    negative_prompt = (
        "blurry, low quality, distorted, deformed, watermark, text, logo, "
        "oversaturated, burnt food, unappetizing, cartoon, illustration, 3d render"
    )

    print(f"🎨 [SDXL] Đang vẽ ảnh ({width}x{height}) với prompt:\n   {sdxl_prompt}")

    try:
        # Không lưu gradient, giảm đáng kể RAM khi chạy inference
        with torch.inference_mode():
            image = pipe(
                prompt=sdxl_prompt,
                negative_prompt=negative_prompt,
                width=width,
                height=height,
                num_inference_steps=num_inference_steps,
                guidance_scale=guidance_scale,
            ).images[0]

        image.save(output_path)
        print(f"✅ [SDXL] Đã lưu ảnh tại: {output_path}")
        return output_path

    finally:
        # Nếu hàm tự load pipe thì giải phóng hẳn để nhường RAM cho Playwright/Chromium
        if owns_pipe:
            del pipe
        gc.collect()
        if torch.backends.mps.is_available():
            torch.mps.empty_cache()