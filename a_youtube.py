import argparse

from functions.playwright_youtube import play_videos
from functions.rest_api import wp_get_youtube_links

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Lấy và chạy danh sách video YouTube từ WordPress")
    parser.add_argument(
        "-s", "--is-short", "--is_short",
        action="store_true",
        dest="is_short",
        help="Bật chế độ lấy video Shorts (mặc định: False)"
    )
    parser.add_argument(
        "-p", "--per-page", "--per_page",
        type=int,
        default=5,
        dest="per_page",
        help="Số lượng video cần lấy (mặc định: 5)"
    )
    args = parser.parse_args()

    print(f"🔍 Đang lấy {args.per_page} video (is_short={args.is_short})...")
    videos = wp_get_youtube_links(is_short=args.is_short, per_page=args.per_page)

    if videos:
        play_videos(videos)
    else:
        print("⚠️ Không tìm thấy video nào.")