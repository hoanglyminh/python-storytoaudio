import random
import json

from functions.playwright_facebook import post_to_fanpage_by_playwright
from functions.ai_ollama import goi_y_nguyen_lieu, tao_cong_thuc
from functions.image import generate_dish_image
from functions.utils import remove_temp_file

FANPAGE_ASSET_ID = "646503535771746"

def format_facebook_caption_for_json(recipe_json_str: str) -> str | None:
    """Chuyển chuỗi JSON từ tao_cong_thuc thành bài đăng Facebook dễ đọc."""
    try:
        data = json.loads(recipe_json_str)
    except (json.JSONDecodeError, TypeError) as e:
        print(f"❌ Lỗi parse JSON công thức: {e}")
        return None

    ten_mon = data.get("ten_mon", "Món ngon hôm nay").strip()
    thoi_gian = data.get("thoi_gian_nau", "30 phút").strip()
    nguyen_lieu = data.get("nguyen_lieu", [])
    cac_buoc = data.get("cac_buoc", [])
    trinh_bay = data.get("trinh_bay", [])

    lines = [
        f"🍽️ HÔM NAY ĂN GÌ: {ten_mon.upper()}",
        f"⏱️ Thời gian nấu: {thoi_gian}",
        "",
        "🛒 NGUYÊN LIỆU CẦN CHUẨN BỊ:",
    ]
    for nl in nguyen_lieu:
        lines.append(f"- {nl}")

    lines.append("")
    lines.append("👩‍🍳 CÁC BƯỚC THỰC HIỆN:")
    for idx, buoc in enumerate(cac_buoc, start=1):
        lines.append(f"{idx}. {buoc}")

    if trinh_bay:
        lines.append("")
        lines.append("✨ MẸO NHỎ / TRÌNH BÀY:")
        for tip in trinh_bay:
            lines.append(f"- {tip}")

    lines.append("")
    lines.append("#CongThucNauAn #BuaComGiaDinh #MonNgonMoiNgay #HomNayAnGi")

    return "\n".join(lines).strip()

def auto_generate_and_post_recipe(
    chu_de: str = "bữa tối gia đình Việt",
    thoi_gian: str = "30 phút",
    headless: bool = True,
    asset_id: str | None = None,
    max_retries: int = 3,
) -> bool:
    # Bước 1: Gợi ý nguyên liệu
    print(f"\n🎲 [1/4] Đang gợi ý nguyên liệu cho chủ đề: {chu_de}...")
    nguyen_lieu = goi_y_nguyen_lieu(chu_de=chu_de)
    if not nguyen_lieu:
        print("❌ Không tạo được nguyên liệu.")
        return False
    print(f"🥬 Nguyên liệu đã chọn: {nguyen_lieu}\n")

    # Bước 2: Tạo công thức + sdxl_prompt
    data = None
    caption = None
    for attempt in range(1, max_retries + 1):
        print(f"🍳 [2/4] Đang tạo công thức (lần thử {attempt}/{max_retries})...")
        raw_json = tao_cong_thuc(nguyen_lieu=nguyen_lieu, thoi_gian=thoi_gian)
        if not raw_json:
            print("⚠️ Bị dừng giữa chừng, đang thử lại...\n")
            continue
        try:
            data = json.loads(raw_json)
            caption = format_facebook_caption_for_json(raw_json)
            if caption and data.get("sdxl_prompt"):
                break
        except json.JSONDecodeError:
            continue

    if not data or not caption:
        print("❌ Không tạo được công thức/prompt hợp lệ.")
        return False

    # Bước 3 & 4: Vẽ ảnh -> Đăng Facebook -> Luôn xóa ảnh tạm sau khi xong
    image_path = None
    try:
        print("🎨 [3/4] Đang tạo ảnh món ăn bằng SDXL...")
        image_path = generate_dish_image(sdxl_prompt=data["sdxl_prompt"])

        print("📢 [4/4] Đang đăng bài kèm ảnh lên Facebook Fanpage...")
        return post_to_fanpage_by_playwright(
            caption=caption,
            video_path=image_path, 
            headless=headless,
            asset_id=asset_id,
    )
    finally:
        # Chạy sau khi return (dù thành công hay thất bại)
        remove_temp_file(image_path)

if __name__ == "__main__":

    success = auto_generate_and_post_recipe(
        chu_de="món mặn đưa cơm cho bữa tối",
        thoi_gian=f"30 phút",
        headless=True,
        asset_id=FANPAGE_ASSET_ID,
    )
    if success:
        print("🎉 Hoàn tất!")
    else:
        print("💥 Có lỗi xảy ra.")