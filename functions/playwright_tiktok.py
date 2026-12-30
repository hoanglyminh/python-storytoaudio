import os
import sys
import time
from playwright.sync_api import sync_playwright

# Thêm thư mục gốc của project vào sys.path khi chạy file trực tiếp
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Tái sử dụng trực tiếp hàm mở Chrome thật và thư mục fb_session
from functions.playwright_facebook import _launch_browser

TIKTOK_UPLOAD_URL = "https://www.tiktok.com/tiktokstudio/upload?from=upload"


def login_tiktok_in_existing_session():
    """
    Mở đúng profile ./fb_session hiện có để đăng nhập thêm TikTok 1 lần.
    """
    with sync_playwright() as p:
        context = _launch_browser(p, headless=False)
        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://www.tiktok.com/login", wait_until="domcontentloaded")
        print("\n🔑 Vui lòng đăng nhập TikTok trên cửa sổ Chrome (profile fb_session) vừa mở.")
        input("👉 Đăng nhập xong, nhấn Enter tại đây để lưu phiên...")
        context.close()
        print("✅ Đã lưu phiên TikTok chung vào fb_session!")


def post_to_tiktok_by_playwright(
    video_path: str,
    caption: str,
    headless: bool = False,
    wait_after_post: int = 30,
) -> bool:
    """
    Tự động đăng bài viết và video MP4 lên TikTok Studio dùng chung thư mục ./fb_session.
    """
    abs_video_path = os.path.abspath(video_path)
    if not os.path.exists(abs_video_path):
        print(f"❌ [TikTok] Không tìm thấy file video: {abs_video_path}")
        return False

    print(f"\n🎵 [TikTok] Bắt đầu upload: {os.path.basename(abs_video_path)}")

    try:
        with sync_playwright() as p:
            context = _launch_browser(p, headless=headless)
            page = context.pages[0] if context.pages else context.new_page()
            page.set_default_timeout(60000)

            page.goto(TIKTOK_UPLOAD_URL, wait_until="domcontentloaded")
            time.sleep(3)

            if "login" in page.url.lower():
                print("❌ [TikTok] Chưa đăng nhập TikTok trong fb_session hoặc phiên đã hết hạn!")
                context.close()
                return False

            # 1. Nạp file video
            file_input = page.locator('input[type="file"]').first
            file_input.wait_for(state="attached", timeout=30000)
            file_input.set_input_files(abs_video_path)
            print("📤 [TikTok] Đã nạp video, đang chờ xử lý...")

            # 2. Nhập caption + hashtag
            caption_box = page.locator('div[contenteditable="true"]').first
            caption_box.wait_for(state="visible", timeout=60000)
            time.sleep(2)
            caption_box.click()
            # Dùng Meta+A trên macOS (Darwin), Control+A trên Linux/Windows
            select_all_key = "Meta+A" if sys.platform == "darwin" else "Control+A"
            page.keyboard.press(select_all_key)
            page.keyboard.press("Backspace")
            time.sleep(0.5)
            page.keyboard.insert_text(caption)
            time.sleep(1.5)
            page.keyboard.press("Escape")
            time.sleep(1)

            # 3. Chờ nút Đăng khả dụng (ưu tiên selector chính xác của TikTok Studio)
            post_btn = page.locator('button[data-e2e="post_video_button"]').first
            if post_btn.count() == 0:
                post_btn = page.locator(
                    'button:has-text("Post"), button:has-text("Đăng")'
                ).first

            post_btn.wait_for(state="visible", timeout=120000)

            print("⏳ [TikTok] Đang chờ video upload xong 100% để nút Đăng sáng lên...")
            for _ in range(90):
                is_disabled = (
                    post_btn.is_disabled()
                    or post_btn.get_attribute("aria-disabled") == "true"
                )
                if not is_disabled:
                    break
                time.sleep(2)
            else:
                screenshot_path = os.path.abspath("tiktok_debug.png")
                page.screenshot(path=screenshot_path)
                print(f"❌ [TikTok] Quá thời gian chờ upload xong. Đã chụp ảnh: {screenshot_path}")
                context.close()
                return False

            # 4. Cuộn tới và bấm nút Đăng
            post_btn.scroll_into_view_if_needed()
            time.sleep(0.5)
            post_btn.click()
            print("🚀 [TikTok] Đã bấm nút Đăng, đang chờ xác nhận từ TikTok...")

            # 5. Xử lý popup xác nhận "Post now" / "Đăng ngay" nếu có
            try:
                confirm_btn = page.locator(
                    'button:has-text("Post now"), button:has-text("Đăng ngay")'
                ).first
                if confirm_btn.is_visible(timeout=5000):
                    confirm_btn.click()
                    print("👉 [TikTok] Đã bấm xác nhận 'Đăng ngay' trên popup.")
            except Exception:
                pass

            # 6. Chờ xác nhận đăng thành công (hiện thông báo hoặc tự chuyển về /content)
            try:
                page.wait_for_selector(
                    'text="Your video is being uploaded", '
                    'text="Video của bạn đang được tải lên", '
                    'text="Manage your posts", '
                    'text="Quản lý bài đăng của bạn"',
                    timeout=wait_after_post * 1000,
                )
                print("✅ [TikTok] Xác nhận đã đăng video lên TikTok thành công!")
                time.sleep(2)
                context.close()
                return True
            except Exception:
                # Kiểm tra thêm xem URL đã tự chuyển sang trang quản lý bài đăng chưa
                if "tiktokstudio/content" in page.url.lower():
                    print("✅ [TikTok] Đã chuyển về trang quản lý bài đăng TikTok Studio!")
                    context.close()
                    return True

                screenshot_path = os.path.abspath("tiktok_debug.png")
                page.screenshot(path=screenshot_path)
                print(
                    "⚠️ [TikTok] Không thấy xác nhận sau khi bấm Đăng! "
                    f"Hãy mở ảnh kiểm tra: {screenshot_path}"
                )
                context.close()
                return False

    except Exception as e:
        print(f"❌ [TikTok] Lỗi khi upload: {e}")
        return False


if __name__ == "__main__":
    # Chạy 1 lần để đăng nhập thêm TikTok vào fb_session:
    # python functions/tiktok_playwright.py
    login_tiktok_in_existing_session()