import argparse
import asyncio
import html
import os
import random
import sys
import time

from functions.ai_ollama import summarize_chapter_for_shorts

# Import các hàm từ module đã tách
from functions.audio import convert_to_audio, load_model_zerotts
from functions.database import get_random_images_from_db
from functions.image_cover import create_transparent_overlay

from functions.rest_api import (
    notify_and_exit,
    send_telegram_message,
    send_telegram_photo,
    update_link_youtube_to_wp,
    wp_get_chapter_data,
    wp_get_list_story,
)
from functions.utils import remove_temp_file
from functions.video import create_video_with_ass, get_audio_duration
from functions.youtube import upload_video_to_youtube
from functions.playwright_facebook import post_to_fanpage_by_playwright

from constants import DURATION_IMAGE, FB_PAGE_ID_XEMTRUYENMOI

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tự động tạo & đăng video đọc truyện Shorts")
    parser.add_argument(
        "-m", "--manual",
        action="store_true",
        help="Bật chế độ hiện menu chọn truyện thủ công (mặc định là random)."
    )
    args = parser.parse_args()

    print("=============================================================")
    print(" 🚀 HỆ THỐNG TỰ ĐỘNG TẠO VIDEO YOUTUBE SHORTS ĐỌC TRUYỆN ")
    print("=============================================================")

    list_story = wp_get_list_story(is_short=True)
    if not list_story:
        notify_and_exit(
            "⚠️ <b>[Cảnh báo - Shorts]</b> Không có truyện nào hoặc không thể kết nối tới API lấy danh sách truyện!"
        )

    story = None

    if args.manual:
        # CHẾ ĐỘ CHỌN THỦ CÔNG (khi truyền --manual hoặc -m)
        print("\n📚 DANH SÁCH TRUYỆN HIỆN CÓ:")
        for idx, item in enumerate(list_story, start=1):
            name = html.unescape(item.get("story_name", "Không tên"))
            print(f"  {idx}. {name}")
        exit_option = len(list_story) + 1
        print(f"  {exit_option}. Thoát")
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
    else:
        story = random.choice(list_story)

    start_time = time.perf_counter()

    raw_story_name = story.get("story_name", "Không tên")
    story_name = html.unescape(raw_story_name)
    chapter_json_url = story.get("chapter_json")
    playlist_youtube_url = story.get("playlist_youtube")

    if not chapter_json_url:
        notify_and_exit(
            f"❌ <b>[Lỗi - Shorts]</b> Không tìm thấy đường dẫn 'chapter_json' trong truyện: <b>{story_name}</b>"
        )

    chapter_name, content, story_id, chapter_number = wp_get_chapter_data(chapter_json_url)
    if not chapter_name or not content:
        notify_and_exit(
            f"❌ <b>[Lỗi - Shorts]</b> Không thể lấy dữ liệu từ URL chương truyện của: <b>{story_name}</b>"
        )

    print(f"\n📌 Đang xử lý truyện: {story_name} (ID: {story.get('story_id')})")
    print(f"Chương: {chapter_name}")

    # Khai báo tên file dự kiến để kiểm tra
    short_base_name = f"{chapter_name}_short"
    wav_path = f"{chapter_name}.wav"
    video_path = f"{short_base_name}.mp4"

    short_video = None
    image_file: str | None = None
    overlay_portrait_path: str | None = None
    num_images = 0
    youtube_url: str | None = None
    is_updated_wp = False
    
    # 1. Nếu file VIDEO đã tồn tại -> bỏ qua tạo audio & video, đi thẳng tới upload
    if os.path.exists(video_path) and os.path.getsize(video_path) > 0:
        print(f"⏩ Video Shorts đã tồn tại: {video_path}. Chuyển thẳng sang bước upload YouTube...")
        short_video = video_path
        video_duration = get_audio_duration(short_video)
        num_images = max(1, int(video_duration // DURATION_IMAGE) + 1)

    # 2. Nếu chưa có VIDEO -> kiểm tra WAV hoặc tạo mới từ đầu
    else:
        audio_file = None
        if os.path.exists(wav_path) and os.path.getsize(wav_path) > 0:
            print(f"⏩ File audio đã tồn tại: {wav_path}. Bỏ qua bước tóm tắt & TTS, chuyển sang tạo video...")
            audio_file = wav_path
        else:
            summary_text = summarize_chapter_for_shorts(content, story_name, chapter_name)
            if not summary_text:
                notify_and_exit(
                    f"⛔ <b>[Lỗi - Shorts]</b> Tóm tắt nội dung thất bại cho: <b>{story_name} - {chapter_name}</b>"
                )

            tts = load_model_zerotts()
            result = asyncio.run(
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
            if result:
                audio_file, _ = result

        # 3. Nếu đã có audio_file (mới tạo hoặc có sẵn) -> tiến hành tạo video Shorts
        if not audio_file:
            notify_and_exit(
                f"⛔ <b>[Lỗi - Shorts]</b> Dừng tiến trình do lỗi tạo file Audio cho: <b>{story_name} - {chapter_name}</b>"
            )

        print(f"🎬 Sẵn sàng ghép video Shorts với file audio: {audio_file}")

        audio_duration = get_audio_duration(audio_file)
        num_images = max(1, int(audio_duration // DURATION_IMAGE) + 1)
        print(f"⏱️ Thời lượng Audio: {audio_duration:.2f}s -> Cần lấy {num_images} ảnh từ database.")
        images_path = get_random_images_from_db(limit=num_images)

        if not images_path:
            notify_and_exit(
                f"⛔ <b>[Lỗi - Shorts]</b> Không thể query được danh sách hình ảnh từ database cho: <b>{story_name}</b>"
            )
        image_file = images_path[0]

        # Tạo ảnh overlay tiêu đề (dạng đứng)
        overlay_portrait = create_transparent_overlay(
            file_name=f"{chapter_name}_short_ov_dung.png",
            orientation="portrait",
            title=story_name,
            chapter=chapter_name,
        )
        overlay_portrait_path = str(overlay_portrait) if overlay_portrait else None

        short_video = create_video_with_ass(
            audio_path=audio_file,
            image_paths=images_path,
            ass_path="",
            output_mp4_path=short_base_name,
            width=720,
            height=1280,
            enable_subtitles=False,
            crop_fill=True,
            overlay_path=overlay_portrait_path,
            overlay_duration=10.5,
            overlay_interval=8.0,
        )

        # Dọn file PNG overlay tạm
        if overlay_portrait_path and os.path.exists(overlay_portrait_path):
            remove_temp_file(overlay_portrait_path)

        # Xóa file WAV ngay sau khi tạo video MP4 thành công
        if short_video and os.path.exists(short_video) and os.path.getsize(short_video) > 0:
            if os.path.exists(audio_file):
                remove_temp_file(audio_file)
                print(f"🗑️ Đã xóa file WAV tạm: {audio_file}")
        else:
            notify_and_exit(
                f"⛔ <b>[Lỗi - Shorts]</b> Lỗi ở bước ghép Video MP4 cho: <b>{story_name} - {chapter_name}</b>"
            )

    # 4. Upload video Shorts lên YouTube & Facebook Fanpage
    if short_video and os.path.exists(short_video) and os.path.getsize(short_video) > 0:
        short_title = f"Review Truyện {story_name} - {chapter_name} #Shorts #reviewtruyen"
        if len(short_title) > 100:
            short_title = short_title[:97] + "..."

        if playlist_youtube_url:
            short_description = (
                f"Tóm tắt nhanh {chapter_name} - truyện {story_name}.\n\n"
                f"Nghe trọn bộ tại Playlist:\n{playlist_youtube_url}\n\n"
                f"#Shorts #reviewtruyen #tomtattruyen #audiobook"
            )
        else:
            short_description = (
                f"Tóm tắt nhanh {chapter_name} - truyện {story_name}.\n\n"
                f"#Shorts #reviewtruyen #tomtattruyen #audiobook"
            )

        # --- 4.1 Upload lên YouTube ---
        youtube_url = upload_video_to_youtube(
            video_file=short_video,
            title=short_title,
            description=short_description,
            privacy_status="public",
            tags=["shorts", "reviewtruyen", "tomtattruyen", "audiobook", "truyen"],
        )

        if not youtube_url:
            send_telegram_message(
                f"❌ <b>[Lỗi - Shorts]</b> Upload YouTube thất bại cho chương: <b>{story_name} - {chapter_name}</b>"
            )
        else:
            is_updated_wp = update_link_youtube_to_wp(
                story_id=story_id,
                chapter_number=chapter_number,
                yb_short_url=youtube_url,
            )

        # --- 4.2 Upload video lên Facebook Fanpage ---
        fb_caption = (
            f"👉 Review Truyện {story_name} - {chapter_name}\n\n"
            + (f"🎧 Nghe trọn bộ tại: {playlist_youtube_url}\n\n" if playlist_youtube_url else "")
            + f"#reviewtruyen #tomtattruyen #audiobook #truyenonline #reels "
        )

        print("📘 Đang tiến hành đăng video lên Facebook Fanpage...")
        fb_post_ok = post_to_fanpage_by_playwright(
            caption=fb_caption,
            video_path=short_video,
            headless=True,
            asset_id=FB_PAGE_ID_XEMTRUYENMOI,
        )

        if not fb_post_ok:
            send_telegram_message(
                f"❌ <b>[Lỗi - Shorts]</b> Đăng video lên Facebook Fanpage thất bại cho: <b>{story_name} - {chapter_name}</b>"
            )

        time.sleep(5)

        elapsed = time.perf_counter() - start_time
        yt_status = "✅ Thành công" if youtube_url else "❌ Thất bại"
        wp_status = "✅ Đã cập nhật WP" if is_updated_wp else "⚠️ Lỗi/Bỏ qua"
        fb_status = "✅ Thành công" if fb_post_ok else "❌ Thất bại"

        summary_msg = (
            f"🎬 <b>[Hoàn tất Shorts]</b>\n"
            f"📖 Truyện: <b>{story_name}</b>\n"
            f"📌 Chương: <b>{chapter_name}</b>\n"
            f"🖼️ Số lượng ảnh: <b>{num_images}</b>\n"
            f"▶️ YT Shorts: {yt_status}"
            + (f"\n🔗 Link: {youtube_url}" if youtube_url else "")
            + f"\n📘 FB Fanpage: {fb_status}"
            + f"\n🌐 WordPress: {wp_status}\n"
            f"⏱️ Thời gian: <b>{elapsed:.1f}s</b>"
        )

        if image_file and os.path.exists(image_file):
            send_telegram_photo(image_file, summary_msg)
        else:
            send_telegram_message(summary_msg)

        # Chỉ xóa video tạm khi cả YouTube, WP và Facebook đều thành công
        if youtube_url and is_updated_wp and fb_post_ok:
            if os.path.exists(short_video):
                remove_temp_file(short_video)
        else:
            print(
                "⚠️ Có bước chưa thành công "
                f"(YouTube: {'OK' if youtube_url else 'LỖI'}, "
                f"WP: {'OK' if is_updated_wp else 'LỖI'}, "
                f"Facebook: {'OK' if fb_post_ok else 'LỖI'}) -> "
                f"Giữ lại file MP4: {short_video}"
            )

        print("🎉 Hoàn tất upload YouTube, Facebook Fanpage và cập nhật WP!\n")
        print(f"⏱️ Tổng thời gian thực hiện: {elapsed:.2f} giây (tương đương {elapsed/60:.2f} phút)")