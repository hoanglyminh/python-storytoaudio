import asyncio
import html
import os
import sys
import time

# Import các hàm từ module đã tách
from functions.ai_ollama import summarize_chapter_for_shorts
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
from functions.utils import extract_playlist_id, remove_temp_file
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

  mp4_file = f"{chapter_name}.mp4"
  mp4_dung_file = f"{chapter_name}_dung.mp4"
  ass_file = f"{chapter_name}.ass"
  short_base_name = f"{chapter_name}_short"
  short_mp4_file = f"{short_base_name}.mp4"

  print(f"\n📌 BẮT ĐẦU XỬ LÝ CHƯƠNG: {chapter_name}")

  tts = None
  images_path = None
  video_file: str | None = None
  facebook_video: str | None = None
  short_video: str | None = None
  image_file: str | None = None
  num_images = 0

  # =====================================================================
  # PHẦN 1: TẠO VIDEO FULL & VIDEO DỌC FACEBOOK
  # =====================================================================
  if os.path.exists(mp4_file) and os.path.getsize(mp4_file) > 0:
    print(f"⚡ Phát hiện file MP4 đã tồn tại: {mp4_file}")
    print(
        "⏩ Bỏ qua bước tạo Audio và Video Full -> Chuyển trực tiếp sang"
        " Upload..."
    )
    video_file = mp4_file
    if os.path.exists(mp4_dung_file) and os.path.getsize(mp4_dung_file) > 0:
      facebook_video = mp4_dung_file
    video_duration = get_audio_duration(video_file)
    num_images = max(1, int(video_duration // DURATION_IMAGE) + 1)
  else:
    tts = load_model_zerotts()
    audio_result = asyncio.run(
        convert_to_audio(
            chapter_name=chapter_name,
            story_name=story_name,
            content=content,
            tts=tts,
            ad_interval=50,
        )
    )
    if not audio_result:
      notify_and_exit(
          "⛔ <b>[Lỗi]</b> Dừng tiến trình do lỗi tạo file Audio hoặc Phụ đề"
          f" cho: <b>{story_name} - {chapter_name}</b>"
      )

    audio_file, ass_file = audio_result
    audio_duration = get_audio_duration(audio_file)
    num_images = max(1, int(audio_duration // DURATION_IMAGE) + 1)
    print(
        f"⏱️ Thời lượng Audio: {audio_duration:.2f}s -> Cần lấy {num_images}"
        " ảnh từ database."
    )
    images_path = get_random_images_from_db(limit=num_images)
    if not images_path:
      notify_and_exit(
          "⛔ <b>[Lỗi]</b> Không thể query được danh sách hình ảnh từ database"
          f" cho: <b>{story_name}</b>"
      )
    image_file = images_path[0]

    video_file = create_video_with_ass(
        audio_path=audio_file,
        image_paths=images_path,
        ass_path=ass_file,
        output_mp4_path=chapter_name,
        width=1344,
        height=768,
        enable_subtitles=True,
        crop_fill=False,
    )

    facebook_video = create_video_with_ass(
        audio_path=audio_file,
        image_paths=images_path,
        ass_path=ass_file,
        output_mp4_path=f"{chapter_name}_dung",
        width=720,
        height=1280,
        enable_subtitles=False,
        crop_fill=True,
    )

    if video_file and facebook_video:
      remove_temp_file(audio_file)
      remove_temp_file(ass_file)
    else:
      notify_and_exit(
          "⛔ <b>[Lỗi]</b> Lỗi ở bước ghép Video MP4 cho: <b>{story_name} -"
          f" {chapter_name}</b>"
      )

  # =====================================================================
  # PHẦN 2: TẠO VIDEO SHORTS (TÓM TẮT OLLAMA -> TTS -> MP4 9:16)
  # =====================================================================
  if os.path.exists(short_mp4_file) and os.path.getsize(short_mp4_file) > 0:
    print(f"⚡ Phát hiện file Shorts đã tồn tại: {short_mp4_file}")
    short_video = short_mp4_file
  else:
    print(f"\n✂️ Bắt đầu tạo video Shorts cho: {chapter_name}")
    summary_text = summarize_chapter_for_shorts(
        content, story_name, chapter_name
    )
    if summary_text:
      if tts is None:
        tts = load_model_zerotts()
      short_audio_result = asyncio.run(
          convert_to_audio(
              story_name=story_name,
              chapter_name=chapter_name,
              content=summary_text,
              tts=tts,
              ad_interval=0,
              text_intro="",
              text_ad="",
              text_outtro="",
              create_subtitle=False,
              prefix="short",
          )
      )
      if short_audio_result:
        short_audio_file, _ = short_audio_result
        short_duration = get_audio_duration(short_audio_file)
        short_num_images = max(1, int(short_duration // DURATION_IMAGE) + 1)

        # Tái sử dụng ảnh đã query nếu đủ số lượng, ngược lại query mới
        if images_path and len(images_path) >= short_num_images:
          short_images_path = images_path[:short_num_images]
        else:
          short_images_path = get_random_images_from_db(limit=short_num_images)

        if short_images_path:
          short_video = create_video_with_ass(
              audio_path=short_audio_file,
              image_paths=short_images_path,
              ass_path="",
              output_mp4_path=short_base_name,
              width=720,
              height=1280,
              enable_subtitles=False,
              crop_fill=True,
          )
          if (
              short_video
              and os.path.exists(short_video)
              and os.path.getsize(short_video) > 0
          ):
            if os.path.exists(short_audio_file):
              remove_temp_file(short_audio_file)
              print(f"🗑️ Đã xóa file WAV Shorts tạm: {short_audio_file}")
        else:
          print("⚠️ Không lấy được ảnh cho video Shorts.")
    else:
      print("⚠️ Ollama không trả về nội dung tóm tắt cho Shorts.")

  # =====================================================================
  # PHẦN 3: UPLOAD ĐA NỀN TẢNG & CẬP NHẬT WORDPRESS API
  # =====================================================================
  if video_file:
    playlist_id = (
        extract_playlist_id(playlist_youtube_url)
        if playlist_youtube_url
        else None
    )
    raw_title = f"[Truyện Audio] {chapter_name} - {story_name}"

    youtube_title = raw_title[:87] + "..." if len(raw_title) > 90 else raw_title
    youtube_description = (
        f"Nghe truyện {story_name} - {chapter_name}.\n\n{content[:120]}...\n\nPlaylist:"
        f" {playlist_youtube_url}"
        if playlist_youtube_url
        else f"Nghe truyện {story_name} - {chapter_name}."
    )

    youtube_url = upload_video_to_youtube(
        video_file=video_file,
        title=youtube_title,
        description=youtube_description,
        privacy_status="public",
        playlist_id=playlist_id,
    )

    if not youtube_url:
      fail_msg = (
          "❌ <b>[Lỗi]</b> Upload YouTube thất bại cho chương:"
          f" <b>{story_name} - {chapter_name}</b>"
      )
      send_telegram_message(fail_msg)
    else:
      # Ghép thêm playlist_id vào youtube_url nếu có
      if playlist_id and "list=" not in youtube_url:
        separator = "&" if "?" in youtube_url else "?"
        youtube_url = f"{youtube_url}{separator}list={playlist_id}"

      # 1. Cập nhật ngay youtube_url (video full) lên WordPress
      is_updated_wp = update_link_youtube_to_wp(
          story_id=story_id,
          chapter_number=chapter_number,
          youtube_url=youtube_url,
      )
      time.sleep(5)

      # 2. Đăng video dọc lên Facebook qua Playwright
      fb_video_ok = False
      if facebook_video and os.path.exists(facebook_video):
        fb_video_caption = (
            f"{raw_title}\n\nNghe trọn bộ tại: {playlist_youtube_url}"
            if playlist_youtube_url
            else raw_title
        )
        fb_video_ok = post_to_fanpage_by_playwright(
            caption=fb_video_caption,
            video_path=facebook_video,
            headless=True,
            asset_id=FB_PAGE_ASSET_ID,
        )
      time.sleep(5)

      # 3. Đăng bài kèm link YouTube lên Facebook qua Playwright
      fb_link_caption = (
          f"👉 Nghe truyện {story_name} - {chapter_name}\n\n"
          f"{youtube_url}\n\n"
          f"{content[:200]}..."
      )
      fb_post_ok = post_to_fanpage_by_playwright(
          caption=fb_link_caption,
          video_path=None,
          headless=True,
          asset_id=FB_PAGE_ASSET_ID,
      )

      # 4. Upload video Shorts lên YouTube Shorts, cập nhật yb_short_url & đăng TikTok
      short_youtube_url = None
      is_updated_short_wp = False
      tiktok_ok = False

      if (
          short_video
          and os.path.exists(short_video)
          and os.path.getsize(short_video) > 0
      ):
        short_title = (
            f"Review Truyện {story_name} - {chapter_name} #Shorts #reviewtruyen"
        )
        if len(short_title) > 100:
          short_title = short_title[:97] + "..."

        short_description = (
            f"Tóm tắt nhanh {chapter_name} - truyện {story_name}.\n\nNghe bản"
            f" đầy đủ: {youtube_url}\n\n#Shorts #reviewtruyen #tomtattruyen"
            " #audiobook"
        )

        # 4.1 Upload YouTube Shorts
        short_youtube_url = upload_video_to_youtube(
            video_file=short_video,
            title=short_title,
            description=short_description,
            privacy_status="public",
            tags=[
                "shorts",
                "reviewtruyen",
                "tomtattruyen",
                "audiobook",
                "truyen",
            ],
        )

        # 4.2 Cập nhật yb_short_url lên WordPress ngay sau khi có link Shorts
        if short_youtube_url:
          is_updated_short_wp = update_link_youtube_to_wp(
              story_id=story_id,
              chapter_number=chapter_number,
              yb_short_url=short_youtube_url,
          )

        time.sleep(5)

        # 4.3 Đăng TikTok (chạy ẩn)
        tiktok_caption = (
            f"Review Truyện {story_name} - {chapter_name} #reviewtruyen"
            " #tomtattruyen #truyenaudio #audiobook"
        )
        tiktok_ok = post_to_tiktok_by_playwright(
            video_path=short_video,
            caption=tiktok_caption,
            headless=True,
        )

      # 5. Tổng hợp trạng thái các kênh để báo cáo 1 lần duy nhất cho Telegram
      api_status = (
          "✅ Đã cập nhật WP"
          if is_updated_wp
          else "⚠️ <b>Lỗi cập nhật WP API</b>"
      )
      short_api_status = (
          "✅ Đã cập nhật"
          if is_updated_short_wp
          else "⚠️ Thất bại / Bỏ qua"
      )
      fb_post_status = "✅ Thành công" if fb_post_ok else "⚠️ Thất bại"
      fb_video_status = "✅ Thành công" if fb_video_ok else "⚠️ Thất bại"
      tiktok_status = "✅ Thành công" if tiktok_ok else "⚠️ Thất bại / Bỏ qua"
      short_link_text = (
          short_youtube_url if short_youtube_url else "⚠️ Thất bại / Chưa tạo"
      )

      summary_msg = (
          f"🚀 <b>[Hoàn tất xử lý chương]</b>\n"
          f"📖 Truyện: <b>{story_name}</b>\n"
          f"📌 Chương: <b>{chapter_name}</b>\n"
          f"🖼️ Số lượng ảnh: <b>{num_images}</b>\n"
          f"🔗 Youtube Full: {youtube_url}\n"
          f"🌐 WP Full: {api_status}\n"
          f"⚡ Youtube Shorts: {short_link_text}\n"
          f"🌐 WP Shorts: {short_api_status}\n"
          f"🎵 TikTok: {tiktok_status}\n"
          f"📘 FB Link Post: {fb_post_status}\n"
          f"🎬 FB Video: {fb_video_status}\n"
      )

      if image_file and os.path.exists(image_file):
        send_telegram_photo(image_file, summary_msg)
      else:
        send_telegram_message(summary_msg)

      # 6. Dọn dẹp file tạm sau khi mọi tác vụ đã chạy xong
      if fb_video_ok and facebook_video:
        remove_temp_file(facebook_video)
      if is_updated_wp:
        remove_temp_file(mp4_file)
      if short_video and is_updated_short_wp and tiktok_ok:
        remove_temp_file(short_video)
        print(f"🗑️ Đã xóa file Shorts MP4 tạm: {short_video}")

  end_time = time.perf_counter()
  elapsed_time = end_time - start_time
  print(
      f"⏱️ Tổng thời gian thực hiện: {elapsed_time:.2f} giây (tương đương"
      f" {elapsed_time/60:.2f} phút)"
  )