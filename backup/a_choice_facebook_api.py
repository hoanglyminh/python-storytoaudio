import asyncio
import html
import os
import sys
import time

# Import các hàm từ module đã tách
from functions.audio import convert_to_audio, load_model_zerotts
from functions.database import get_random_images_from_db
from functions.rest_api import (
    send_telegram_message,
    send_telegram_photo,
    update_link_youtube_to_wp,
    wp_get_chapter_data,
    wp_get_list_story,
    notify_and_exit
)
from functions.utils import extract_playlist_id, remove_temp_file
from functions.video import create_video_with_ass, get_audio_duration
from functions.youtube import upload_video_to_youtube
from functions.facebook_api import post_youtube_link_to_page, upload_video_chunked_to_page

from constants import DURATION_IMAGE

if __name__ == "__main__":
    print("=============================================================")
    print(" 🚀 HỆ THỐNG TỰ ĐỘNG TẠO VIDEO YOUTUBE ĐỌC TRUYỆN ")
    print("=============================================================")

    list_story = wp_get_list_story()
    if not list_story:
        notify_and_exit(
            "⚠️ <b>[Cảnh báo]</b> Không có truyện nào hoặc không thể kết nối tới API lấy danh sách truyện!"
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
            choice = int(input(f"\n👉 Nhập số thứ tự truyện muốn làm (1-{exit_option}): ").strip())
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

    # Bắt đầu tính giờ sau khi đã chọn xong truyện
    start_time = time.perf_counter()

    raw_story_name = story.get("story_name", "Không tên")
    story_name = html.unescape(raw_story_name)
    chapter_json_url = story.get("chapter_json")
    playlist_youtube_url = story.get("playlist_youtube")

    if not chapter_json_url:
        notify_and_exit(
            f"❌ <b>[Lỗi]</b> Không tìm thấy đường dẫn 'chapter_json' trong truyện: <b>{story_name}</b>"
        )

    print(f"\n📌 Đang xử lý truyện: {story_name} (ID: {story.get('story_id')})")
    print(f"🔗 URL JSON chương: {chapter_json_url}")

    chapter_name, content, story_id, chapter_number = wp_get_chapter_data(chapter_json_url)
    if not chapter_name or not content:
        notify_and_exit(
            f"❌ <b>[Lỗi]</b> Không thể lấy dữ liệu từ URL chương truyện của: <b>{story_name}</b>"
        )

    mp4_file = f"{chapter_name}.mp4"
    mp4_dung_file = f"{chapter_name}_dung.mp4"
    ass_file = f"{chapter_name}.ass"

    print(f"\n📌 BẮT ĐẦU XỬ LÝ CHƯƠNG: {chapter_name}")

    video_file: str | None = None
    facebook_video: str | None = None
    image_file: str | None = None
    num_images = 0

    # TRƯỜNG HỢP 1: ĐÃ CÓ FILE MP4 -> CHUYỂN NGAY SANG UPLOAD
    if os.path.exists(mp4_file) and os.path.getsize(mp4_file) > 0:
        print(f"⚡ Phát hiện file MP4 đã tồn tại: {mp4_file}")
        print("⏩ Bỏ qua bước tạo Audio và Video -> Chuyển trực tiếp sang Upload YouTube...")
        video_file = mp4_file
        if os.path.exists(mp4_dung_file) and os.path.getsize(mp4_dung_file) > 0:
            facebook_video = mp4_dung_file
        video_duration = get_audio_duration(video_file)
        num_images = max(1, int(video_duration // DURATION_IMAGE) + 1)

    # TRƯỜNG HỢP 2: CHƯA CÓ MP4 -> TẠO AUDIO VÀ GHÉP VIDEO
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
                f"⛔ <b>[Lỗi]</b> Dừng tiến trình do lỗi tạo file Audio hoặc Phụ đề cho: <b>{story_name} - {chapter_name}</b>"
            )

        audio_file, ass_file = audio_result
        audio_duration = get_audio_duration(audio_file)
        num_images = max(1, int(audio_duration // DURATION_IMAGE) + 1)
        print(f"⏱️ Thời lượng Audio: {audio_duration:.2f}s -> Cần lấy {num_images} ảnh từ database.")
        images_path = get_random_images_from_db(limit=num_images)
        if not images_path:
            notify_and_exit(
                f"⛔ <b>[Lỗi]</b> Không thể query được danh sách hình ảnh từ database cho: <b>{story_name}</b>"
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
                f"⛔ <b>[Lỗi]</b> Lỗi ở bước ghép Video MP4 cho: <b>{story_name} - {chapter_name}</b>"
            )

    # BƯỚC UPLOAD YOUTUBE & CẬP NHẬT REST API
    if video_file:
        playlist_id = extract_playlist_id(playlist_youtube_url) if playlist_youtube_url else None
        raw_title = f"[Truyện Audio] {chapter_name} - {story_name}"

        youtube_title = raw_title[:87] + "..." if len(raw_title) > 90 else raw_title
        youtube_description = (
            f"Nghe truyện {story_name} - {chapter_name}.\n\n{content[:120]}...\n\nPlaylist: {playlist_youtube_url}"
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
            fail_msg = f"❌ <b>[Lỗi]</b> Upload YouTube thất bại cho chương: <b>{story_name} - {chapter_name}</b>"
            send_telegram_message(fail_msg)
        else:
            # 1. Ưu tiên cập nhật WordPress API trước để tránh lặp chương ở lần chạy sau
            is_updated = update_link_youtube_to_wp(
                story_id=story_id,
                chapter_number=chapter_number,
                youtube_url=youtube_url,
            )

            # 2. Đăng link & video dọc lên Facebook
            fb_post_results = post_youtube_link_to_page(
                title=f"[Link Truyện Audio] {story_name} - {chapter_name}",
                description=f"{content[:120]}...",
                youtube_url=youtube_url,
            )

            fb_video_results = []
            if facebook_video and os.path.exists(facebook_video):
                fb_video_title = (
                    f"{raw_title}\n\nPlaylist Youtube: {playlist_youtube_url}"
                    if playlist_youtube_url
                    else raw_title
                )
                fb_video_results = upload_video_chunked_to_page(
                    video_path=facebook_video,
                    title=fb_video_title,
                )

            # 3. Tổng hợp trạng thái các kênh để báo cáo 1 lần duy nhất
            api_status = "✅ Đã cập nhật WP" if is_updated else "⚠️ <b>Lỗi cập nhật WP API</b>"

            fb_line = (
                "\n".join(
                    f'📘 Facebook ({item.get("page_name", "Page")}): <a href="{item["url"]}">Xem bài viết</a>'
                    for item in fb_post_results
                    if item.get("url")
                )
                or "📘 Facebook: Đã đăng"
                if fb_post_results
                else "📘 Facebook: ⚠️ Chưa đăng được"
            )

            fb_video_line = (
                "\n".join(
                    f'🎬 Video FB ({item.get("page_name", "Page")}): <a href="{item["url"]}">Xem video</a>'
                    for item in fb_video_results
                    if item.get("url")
                )
                or "🎬 Video FB: Đã đăng"
                if fb_video_results
                else "🎬 Video FB: ⚠️ Chưa đăng"
            )

            summary_msg = (
                f"🚀 <b>[Hoàn tất xử lý chương]</b>\n"
                f"📖 Truyện: <b>{story_name}</b>\n"
                f"📌 Chương: <b>{chapter_name}</b>\n"
                f"🖼️ Số lượng ảnh: <b>{num_images}</b>\n"
                f"🔗 Youtube: {youtube_url}\n"
                f"🌐 WordPress: {api_status}\n"
                f"{fb_line}\n"
                f"{fb_video_line}"
            )

            if image_file and os.path.exists(image_file):
                send_telegram_photo(image_file, summary_msg)
            else:
                send_telegram_message(summary_msg)

            # 4. Dọn dẹp file tạm sau khi mọi tác vụ đã chạy xong
            if fb_video_results and facebook_video:
                remove_temp_file(facebook_video)
            if is_updated:
                remove_temp_file(mp4_file)

    end_time = time.perf_counter()
    elapsed_time = end_time - start_time
    print(f"⏱️ Tổng thời gian thực hiện: {elapsed_time:.2f} giây (tương đương {elapsed_time/60:.2f} phút)")