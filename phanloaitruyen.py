import asyncio
import html
import os
import sys
import time

# Import các hàm từ module đã tách
from functions.ai_ollama import classify_sentence_with_ollama
from functions.audio import convert_to_audio, load_model_zerotts
from functions.database import get_random_images_from_db
from functions.facebook_playwright import post_to_fanpage_by_playwright
from functions.rest_api import (
    notify_and_exit,
    send_telegram_message,
    send_telegram_photo,
    update_link_youtube_to_wp,
    wp_get_chapter_data,
    wp_get_list_story,
)
from functions.tiktok_playwright import post_to_tiktok_by_playwright
from functions.utils import extract_playlist_id, remove_temp_file, split_content, save_scenes_to_json
from functions.video import create_video_with_ass, get_audio_duration
from functions.youtube import upload_video_to_youtube

from constants import DURATION_IMAGE, FB_PAGE_ASSET_ID

if __name__ == "__main__":
  print("=============================================================")
  print(" 🚀 HỆ THỐNG TỰ ĐỘNG TẠO VIDEO YOUTUBE ĐỌC TRUYỆN + SHORTS ")
  print("=============================================================")

  list_story = wp_get_list_story()
  if not list_story:
    notify_and_exit(
        "⚠️ <b>[Cảnh báo]</b> Không có truyện nào hoặc không thể kết nối tới"
        " API lấy danh sách truyện!"
    )

  # HIỂN THỊ MENU CHỌN TRUYỆN
  print("\n📚 DANH SÁCH TRUYỆN HIỆN CÓ:")
  for idx, item in enumerate(list_story, start=1):
    name = html.unescape(item.get("story_name", "Không tên"))
    print(f"  {idx}. {name}")
  exit_option = len(list_story) + 1
  print(f"  {exit_option}. Thoát")

  story = None
  while True:
    try:
      choice = int(
          input(
              f"\n👉 Nhập số thứ tự truyện muốn làm (1-{exit_option}): "
          ).strip()
      )
      if choice == exit_option:
        print("👋 Đã thoát chương trình.")
        sys.exit(0)
      if 1 <= choice <= len(list_story):
        story = list_story[choice - 1]
        break
      print(f"⚠️ Vui lòng chọn số từ 1 đến {exit_option}!")
    except ValueError:
      print("⚠️ Vui lòng chỉ nhập số nguyên hợp lệ!")
    except KeyboardInterrupt:
      print("\n👋 Đã hủy thao tác.")
      sys.exit(0)

  start_time = time.perf_counter()

  raw_story_name = story.get("story_name", "Không tên")
  story_name = html.unescape(raw_story_name)
  chapter_json_url = story.get("chapter_json")
  playlist_youtube_url = story.get("playlist_youtube")

  if not chapter_json_url:
    notify_and_exit(
        "❌ <b>[Lỗi]</b> Không tìm thấy đường dẫn 'chapter_json' trong truyện:"
        f" <b>{story_name}</b>"
    )

  print(f"\n📌 Đang xử lý truyện: {story_name} (ID: {story.get('story_id')})")
  print(f"🔗 URL JSON chương: {chapter_json_url}")

  chapter_name, content, story_id, chapter_number = wp_get_chapter_data(
      chapter_json_url
  )
  if not chapter_name or not content:
    notify_and_exit(
        "❌ <b>[Lỗi]</b> Không thể lấy dữ liệu từ URL chương truyện của:"
        f" <b>{story_name}</b>"
    )

  # Chia content thành các chunk, mỗi chunk 5 dòng
  chunks = split_content(content, chunk_size=5)

  all_classified = []
  total_chunks = len(chunks)

  for i, chunk in enumerate(chunks):
      target_sentences = chunk.splitlines()
      prev_sentences = chunks[i - 1].splitlines() if i > 0 else []
      next_sentences = chunks[i + 1].splitlines() if i < total_chunks - 1 else []

      print(f"🤖 Đang phân loại đoạn {i + 1}/{total_chunks} ({len(target_sentences)} câu)...")
      batch_result = classify_sentence_with_ollama(
          target_sentences=target_sentences,
          prev_sentences=prev_sentences,
          next_sentences=next_sentences,
      )
      all_classified.extend(batch_result)

  # Kiểm tra kết quả
  for item in all_classified:
      print(f"[[[{item['voice']} | {item['emotion']}]]] =====> {item['text']}")

  save_scenes_to_json(all_classified, f"{story_id}_{chapter_number}")


  end_time = time.perf_counter()
  elapsed_time = end_time - start_time
  print(f"⏱️ Tổng thời gian thực hiện: {elapsed_time:.2f} giây (tương đương {elapsed_time/60:.2f} phút)")