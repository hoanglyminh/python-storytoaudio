import asyncio
import html
import os
import sys
import time
import argparse
import random

from functions.ai_ollama import summarize_chapter_for_shorts

# Import các hàm từ module đã tách
from functions.audio import convert_to_audio, load_model_zerotts
from functions.database import get_random_images_from_db
from functions.rest_api import (
    update_link_youtube_to_wp,
    wp_get_chapter_data,
    wp_get_list_story
)
from functions.utils import remove_temp_file
from functions.video import create_video_with_ass, get_audio_duration
from functions.youtube import upload_video_to_youtube
from functions.tiktok_playwright import post_to_tiktok_by_playwright

from constants import DURATION_IMAGE, FB_PAGE_ASSET_ID

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tự động tạo & đăng video đọc truyện")
    parser.add_argument(
        "-m", "--manual",
        action="store_true",
        help="Bật chế độ hiện menu chọn truyện thủ công (mặc định là random)."
    )
    args = parser.parse_args()

    print("=============================================================")
    print(" 🚀 HỆ THỐNG TỰ ĐỘNG TẠO VIDEO YOUTUBE ĐỌC TRUYỆN ")
    print("=============================================================")

    list_story = wp_get_list_story(is_short=True)
    if not list_story:
        print("⚠️ [Cảnh báo] Không có truyện nào hoặc không thể kết nối tới API lấy danh sách truyện!")
        sys.exit(0)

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
        print(f"[Lỗi] Không tìm thấy đường dẫn 'chapter_json' trong truyện: {story_name}")

    print(f"\n📌 Đang xử lý truyện: {story_name} (ID: {story.get('story_id')})")
    print(f"🔗 URL JSON chương: {chapter_json_url}")

    chapter_name, content, story_id, chapter_number = wp_get_chapter_data(chapter_json_url)
    if not chapter_name or not content:
        print(f"❌ [Lỗi] Không thể lấy dữ liệu từ URL chương truyện của: {story_name}")

    # Khai báo tên file dự kiến để kiểm tra
    short_base_name = f"{chapter_name}_short"
    wav_path = f"{chapter_name}.wav"
    video_path = f"{short_base_name}.mp4"

    short_video = None

    # 1. Nếu file VIDEO đã tồn tại -> bỏ qua tạo audio & video, đi thẳng tới upload
    if os.path.exists(video_path) and os.path.getsize(video_path) > 0:
        print(f"⏩ Video Shorts đã tồn tại: {video_path}. Chuyển thẳng sang bước upload YouTube...")
        short_video = video_path

    # 2. Nếu chưa có VIDEO -> kiểm tra WAV hoặc tạo mới từ đầu
    else:
        audio_file = None
        if os.path.exists(wav_path) and os.path.getsize(wav_path) > 0:
            print(f"⏩ File audio đã tồn tại: {wav_path}. Bỏ qua bước tóm tắt & TTS, chuyển sang tạo video...")
            audio_file = wav_path
        else:
            summary_text = summarize_chapter_for_shorts(content, story_name, chapter_name)
            if summary_text:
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
        if audio_file:
            print(f"🎬 Sẵn sàng ghép video Shorts với file audio: {audio_file}")

            audio_duration = get_audio_duration(audio_file)
            num_images = max(1, int(audio_duration // DURATION_IMAGE) + 1)
            print(f"⏱️ Thời lượng Audio: {audio_duration:.2f}s -> Cần lấy {num_images} ảnh từ database.")
            images_path = get_random_images_from_db(limit=num_images)

            if not images_path:
                print(
                    f"⛔ [Lỗi] Không thể query được danh sách hình ảnh từ database cho: {story_name}"
                )

            short_video = create_video_with_ass(
                audio_path=audio_file,
                image_paths=images_path,
                ass_path="",
                output_mp4_path=short_base_name,
                width=720,
                height=1280,
                enable_subtitles=False,
                crop_fill=True,
            )

            # Xóa file WAV ngay sau khi tạo video MP4 thành công
            if short_video and os.path.exists(short_video) and os.path.getsize(short_video) > 0:
                if os.path.exists(audio_file):
                    remove_temp_file(audio_file)
                    print(f"🗑️ Đã xóa file WAV tạm: {audio_file}")

    # 4. Upload video Shorts lên YouTube & TikTok
    if short_video and os.path.exists(short_video) and os.path.getsize(short_video) > 0:
        # YouTube giới hạn title tối đa 100 ký tự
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

        youtube_url = upload_video_to_youtube(
            video_file=short_video,
            title=short_title,
            description=short_description,
            privacy_status="public",
            tags=["shorts", "reviewtruyen", "tomtattruyen", "audiobook", "truyen"],
        )

        is_updated_wp = False
        if youtube_url:
            is_updated_wp = update_link_youtube_to_wp(
                story_id=story_id,
                chapter_number=chapter_number,
                yb_short_url=youtube_url,
            )

        time.sleep(5)

        if playlist_youtube_url:
            tiktok_caption = (
                f"Review Truyện {story_name} - {chapter_name}\n"
                f"Nghe trọn bộ tại YouTube: {playlist_youtube_url}\n"
                f"#reviewtruyen #tomtattruyen #truyenaudio #audiobook"
            )
        else:
            tiktok_caption = (
                f"Review Truyện {story_name} - {chapter_name} "
                f"#reviewtruyen #tomtattruyen #truyenaudio #audiobook"
            )

        tiktok_ok = post_to_tiktok_by_playwright(
            video_path=short_video,
            caption=tiktok_caption,
            headless=True,
        )

        if youtube_url and is_updated_wp and tiktok_ok:
            if os.path.exists(short_video):
                remove_temp_file(short_video)
        else:
            print(
                "⚠️ Có bước chưa thành công "
                f"(YouTube: {'OK' if youtube_url else 'LỖI'}, "
                f"WP: {'OK' if is_updated_wp else 'LỖI'}, "
                f"TikTok: {'OK' if tiktok_ok else 'LỖI'}). "
                f"Giữ lại file MP4: {short_video}"
            )
    elapsed = time.perf_counter() - start_time
    print(
        f"🎉 Hoàn tất upload YouTube, cập nhật WP & TikTok trong {elapsed:.1f}s!\n"
        f"🔗 YouTube Shorts: {youtube_url}"
    )