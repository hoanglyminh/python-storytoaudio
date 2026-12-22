import asyncio
import html
import os
import random
import time
from zerotts import ZeroTTS

# Import các hàm từ module đã tách
from functions.audio import convert_to_audio, load_model_zerotts
from functions.database import get_random_images_from_db
from functions.rest_api import (
    send_telegram_message,
    send_telegram_photo,
    update_link_youtube_to_wp,
    wp_get_chapter_data,
    wp_get_list_story,
)
from functions.utils import extract_playlist_id, remove_temp_file
from functions.video import create_video_with_ass, get_audio_duration
from functions.youtube import upload_video_to_youtube
from functions.rest_api import notify_and_exit

from constants import DURATION_IMAGE

if __name__ == "__main__":
    start_time = time.perf_counter()
    print("=============================================================")
    print(" 🚀 HỆ THỐNG TỰ ĐỘNG TẠO VIDEO YOUTUBE ĐỌC TRUYỆN ")
    print("=============================================================")

    list_story = wp_get_list_story()
    if not list_story:
        notify_and_exit(
            "⚠️ <b>[Cảnh báo]</b> Không có truyện nào hoặc không thể kết nối tới API lấy danh sách truyện!"
        )

    story = random.choice(list_story)
    raw_story_name = story.get("story_name", "Không tên")
    story_name = html.unescape(raw_story_name)
    chapter_json_url = story.get("chapter_json")
    playlist_youtube_url = story.get("playlist_youtube")

    if not chapter_json_url:
        notify_and_exit(
            f"❌ <b>[Lỗi]</b> Không tìm thấy đường dẫn 'chapter_json' trong truyện: <b>{story_name}</b>"
        )

    print(f"\n📌 Đang xử lý truyện: {story_name} (ID: {story.get('story_id')}) trong danh sách {len(list_story)} truyện")
    print(f"🔗 URL JSON chương: {chapter_json_url}")

    chapter_name, content, story_id, chapter_number = wp_get_chapter_data(chapter_json_url)
    if not chapter_name or not content:
        notify_and_exit(
            f"❌ <b>[Lỗi]</b> Không thể lấy dữ liệu từ URL chương truyện của: <b>{story_name}</b>"
        )

    print(f"{story_name}: {len(content)}")