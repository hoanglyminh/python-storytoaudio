import json
from ollama import chat
from pydantic import BaseModel

from constants import OLLAMA_MODEL

# Định nghĩa cấu trúc JSON chuẩn
class CookingAction(BaseModel):
    step_number: int
    action_slug: str      # Tên file ngắn gọn (vd: thai_thit_bo)
    sdxl_prompt: str      # Prompt tiếng Anh chi tiết cho SDXL

class RecipeActionList(BaseModel):
    actions: list[CookingAction]

def export_recipe_to_json(article_text: str, output_json_path: str = "cooking_steps.json"):
    
    print(f"🤖 Đang kết nối với Ollama {OLLAMA_MODEL} để phân tích bài viết...")
    
    system_prompt = (
        "Bạn là một chuyên gia ẩm thực và chuyên gia viết prompt cho AI vẽ ảnh Stable Diffusion XL (SDXL). "
        "Nhiệm vụ của bạn là đọc bài viết nấu ăn tiếng Việt, trích xuất các hành động chế biến chính theo trình tự, "
        "và viết prompt tiếng Anh mô tả hành động đó thật chân thực."
    )

    user_prompt = f"""
    Hãy đọc bài viết nấu ăn dưới đây và trích xuất từ 3 đến 5 hành động nấu ăn quan trọng nhất.
    Với mỗi hành động, hãy tạo:
    - step_number: số thứ tự bước (1, 2, 3...)
    - action_slug: tên hành động ngắn gọn viết liền không dấu bằng tiếng Anh (ví dụ: cutting_beef, marinating_meat, stir_frying, plating)
    - sdxl_prompt: đoạn mô tả tiếng Anh thật chi tiết về hành động đôi tay đang thực hiện thao tác đó, nguyên liệu cụ thể trong bài, góc chụp cận cảnh, ánh sáng tự nhiên trong bếp, phong cách nhiếp ảnh ẩm thực chân thực (thêm từ khóa: photorealistic, professional food photography, close-up of hands cooking, cinematic lighting, shallow depth of field, 8k uhd).

    Bài viết nấu ăn:
    \"\"\"{article_text}\"\"\"
    """

    print(f"system_prompt: {system_prompt}")
    print(f"user_prompt: {user_prompt}")

    response = chat(
        model=OLLAMA_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        format=RecipeActionList.model_json_schema(),
        options={"temperature": 0.3}
    )

    # Parse dữ liệu và lưu ra file JSON
    parsed_data = RecipeActionList.model_validate_json(response.message.content)
    
    # Chuyển đổi sang dict thuần để lưu json
    data_to_save = parsed_data.model_dump()
    
    with open(output_json_path, "w", encoding="utf-8") as f:
        json.dump(data_to_save, f, ensure_ascii=False, indent=4)
        
    print(f"✅ Đã lưu thành công danh sách prompt vào file: {output_json_path}")
    return output_json_path

if __name__ == "__main__":
    
    bai_viet_mau = """
    Món thịt bò xào hành tây truyền thống rất đưa cơm. Đầu tiên, thịt bò thăn thái lát mỏng vừa ăn, 
    ướp chút tỏi băm, nước tương và dầu mè trong 10 phút. Hành tây bóc vỏ, dùng dao thái cau tây đều tay. 
    Tiếp theo, đặt chảo lên bếp, phi thơm tỏi rồi trút thịt bò vào đảo nhanh tay trên lửa lớn đến khi thịt chín tái thì múc ra đĩa riêng. 
    Dùng lại chảo đó, cho hành tây vào xào chín tới, sau đó trút thịt bò trở lại đảo đều 30 giây rồi tắt bếp và bày ra đĩa lớn.
    """
    
    export_recipe_to_json(bai_viet_mau, "cooking_steps.json")