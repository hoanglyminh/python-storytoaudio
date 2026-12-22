import html
import random
import time

from functions.database import get_next_chapter_info
from functions.image import generate_chapter_image
from functions.rest_api import wp_get_list_story, wp_get_chapter_data

if __name__ == "__main__":
    print("=============================================================")
    print(" 🚀 HỆ THỐNG TỰ ĐỘNG TẠO IMAGE")
    print("=============================================================")

    list_story = wp_get_list_story()
    
    if not list_story:
        exit()

    story = random.choice(list_story)
    story_name = html.unescape(story.get("story_name", ""))
    story_id = story.get("story_id", 0)
    chapter_json_url = story.get("chapter_json", "")

    print(f"📌 story_name: {story_name}")
    print(f"📌 story_id: {story_id}")

    if not chapter_json_url or not story_id or not story_name:
        print("❌ Không tìm thấy chapter_json_url, story_id hoặc story_name. Vui lòng kiểm tra dữ liệu.")
        exit()

    new_chapter_json_url = get_next_chapter_info(story_id, chapter_json_url)
    if not new_chapter_json_url:
        print("❌ Không tìm thấy chapter mới. Vui lòng kiểm tra dữ liệu.")
        exit()
    print(f"📌 new_chapter_json_url: {new_chapter_json_url}")

    chapter_name, content_chapter, _, chapter_number = wp_get_chapter_data(new_chapter_json_url)
    if not content_chapter or not chapter_number:
        print("❌ Không tìm thấy content_chapter hoặc chapter_number. Vui lòng kiểm tra dữ liệu.")
        exit()

    print(f"📌 chapter_name: {chapter_name} content_chapter: {len(content_chapter)} characters") 
    print(f"📌 chapter_number: {chapter_number}")

    start_time = time.time()
    print(f"⏳ Đang tạo prompts_chapter và vẽ ảnh chương truyện bằng SDXL...")
    chapter_image = generate_chapter_image(content=content_chapter, story_id=story_id, chapter_id=chapter_number)
    end_time = time.time()
    elapsed_time = end_time - start_time
    print(f"⏱️ Tổng thời gian thực hiện: {elapsed_time:.2f} giây (tương đương {elapsed_time/60:.2f} phút)")
