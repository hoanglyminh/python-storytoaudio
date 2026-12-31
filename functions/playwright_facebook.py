import os
import sys
import re
import time
import unicodedata
from playwright.sync_api import sync_playwright

# Cố định đường dẫn tuyệt đối cho thư mục lưu session
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SESSION_DIR = os.path.join(BASE_DIR, "fb_session")

def _get_session_dir(asset_id: str | None = None) -> str:
    """Trả về đường dẫn thư mục session riêng cho từng asset_id."""
    folder = str(asset_id).strip() if asset_id else "default"
    session_dir = os.path.join(SESSION_DIR, folder)
    os.makedirs(session_dir, exist_ok=True)
    return session_dir

def _launch_browser(p, headless: bool, asset_id: str | None = None):
    """
    Ưu tiên dùng Google Chrome thật trên máy để Facebook không xóa session.
    """
    session_dir = _get_session_dir(asset_id)
    launch_kwargs = dict(
        user_data_dir=session_dir,
        headless=headless,
        viewport={"width": 1380, "height": 850},
        args=[
            "--disable-notifications",
            "--disable-blink-features=AutomationControlled",
        ],
        ignore_default_args=["--enable-automation"],
    )
    try:
        return p.chromium.launch_persistent_context(channel="chrome", **launch_kwargs)
    except Exception:
        return p.chromium.launch_persistent_context(**launch_kwargs)

def _normalize_text(text: str) -> str:
    """Chuẩn hóa khoảng trắng, Unicode và ký tự tàng hình để so sánh chính xác giữa chuỗi gốc và DOM."""
    if not text:
        return ""
    # 1. Chuẩn hóa dấu tiếng Việt về cùng dạng NFC
    text = unicodedata.normalize("NFC", text)
    # 2. Xóa các ký tự tàng hình mà Meta/Lexical chèn quanh thẻ link (mà \s không bắt được)
    text = re.sub(r"[\u200b-\u200d\ufeff]", "", text)
    # 3. Thay non-breaking space (\xa0) của trình duyệt thành space thường
    text = text.replace("\xa0", " ")
    # 4. Gộp mọi khoảng trắng liên tiếp (space, tab, \n) thành 1 dấu space duy nhất
    return re.sub(r"\s+", " ", text).strip()

def _has_link_preview(page) -> bool:
    """Kiểm tra chính xác khung bản xem trước liên kết (tránh bắt nhầm avatar Fanpage)."""
    preview_selectors = [
        '[aria-label*="Remove link" i]',
        '[aria-label*="Gỡ bản xem trước" i]',
        '[aria-label*="Xóa bản xem trước" i]',
        'div[role="article"] a[href*="youtube.com"] img',
        'div[role="article"] a[href*="youtu.be"] img',
        'div[role="article"]:has-text("YOUTUBE.COM") img',
    ]
    for sel in preview_selectors:
        try:
            if page.locator(sel).first.is_visible(timeout=500):
                return True
        except Exception:
            continue
    return False

def _fill_and_verify_caption(
    page, textbox, caption: str, has_video: bool = False, max_retries: int = 3
) -> bool:
    """
    Điền caption theo từng dòng, chủ động kích hoạt trình quét thumbnail cho URL
    và xác nhận nội dung khớp 100% với chuỗi gốc.
    """
    mod_key = "Meta" if sys.platform == "darwin" else "Control"
    expected_norm = _normalize_text(caption)
    has_url = bool(re.search(r"https?://\S+", caption)) and not has_video

    for attempt in range(1, max_retries + 1):
        # 1. Focus và xóa sạch nội dung cũ trong textbox
        textbox.click()
        page.wait_for_timeout(300)
        page.keyboard.press(f"{mod_key}+A")
        page.keyboard.press("Backspace")
        page.wait_for_timeout(300)

        # 2. Nhập từng dòng
        lines = caption.split("\n")
        for i, line in enumerate(lines):
            if line:
                if re.search(r"https?://\S+", line):
                    textbox.press_sequentially(line, delay=15)
                    page.keyboard.press("Space")
                    page.wait_for_timeout(200)
                    page.keyboard.press("Backspace")
                else:
                    page.keyboard.insert_text(line)

            if i < len(lines) - 1:
                page.keyboard.press("Enter")
                page.wait_for_timeout(150)

        # 3. Nếu bài có link (và không đính kèm video), chờ khung thumbnail xuất hiện (tối đa 10s)
        if has_url:
            preview_loaded = False
            for _ in range(20):  # 20 * 500ms = 10s
                if _has_link_preview(page):
                    preview_loaded = True
                    print("🖼️ [Playwright FB] Khung thumbnail của link đã hiển thị!")
                    page.wait_for_timeout(1000)  # Chờ thêm 1s cho UI ổn định
                    break
                page.wait_for_timeout(500)

            if not preview_loaded:
                print("⚠️ [Playwright FB] Chưa thấy khung preview sau 10s (kiểm tra lại link hoặc chế độ hiển thị video).")
        else:
            page.wait_for_timeout(1000)

        # 4. Đọc lại nội dung thực tế từ textbox và đối chiếu
        actual_raw = textbox.inner_text()
        actual_norm = _normalize_text(actual_raw)

        if actual_norm == expected_norm:
            print(f"✅ [Playwright FB] Đã xác nhận nội dung khớp 100% (lần thử {attempt}).")
            return True

        print(
            f"⚠️ [Playwright FB] Nội dung chưa khớp ở lần {attempt}/{max_retries}!\n"
            f"   - Mong đợi: {expected_norm[:80]}...\n"
            f"   - Thực tế : {actual_norm[:80]}..."
        )

    return False

def save_login_session(asset_id: str | None = None):
    """
    Chạy 1 lần để đăng nhập Facebook và lưu cookie cố định.
    Muốn lưu riêng Fanpgae riêng thì thêm Page ID vào
    Args:
        asset_id: Page ID
    """

    composer_url = (
        f"https://business.facebook.com/latest/composer?asset_id={asset_id}"
        if asset_id
        else "https://business.facebook.com/latest/composer"
    )
    
    with sync_playwright() as p:
        browser = _launch_browser(p, headless=False, asset_id=asset_id)
        page = browser.new_page()

        # Bước 1: Đăng nhập trên Facebook chính
        page.goto("https://www.facebook.com", timeout=60000)
        print("==================================================")
        print("1. Đăng nhập tài khoản Facebook trên cửa sổ trình duyệt vừa mở.")
        print("2. Khi đã vào trang chủ Facebook (thấy Bảng tin), quay lại đây nhấn ENTER.")
        print("==================================================")
        input("👉 Nhấn ENTER sau khi đăng nhập Facebook xong...")

        # Bước 2: Mở thẳng trang Composer của Business Suite để lưu cookie Business
        print("🔄 Đang mở Meta Business Suite Composer...")
        page.goto(composer_url, timeout=60000)
        print("==================================================")
        print("3. Nếu thấy nút 'Đăng nhập bằng Facebook' trên trang Business, hãy bấm vào đó.")
        print("4. Chờ đến khi màn hình hiện khung 'Tạo bài viết' của Fanpage.")
        print("==================================================")
        input("👉 Nhấn ENTER khi đã thấy khung 'Tạo bài viết' để hoàn tất lưu session...")

        browser.close()
        print(f"✅ Đã lưu phiên đăng nhập thành công!")

def post_to_fanpage_by_playwright(
    caption: str,
    video_path: str | None = None,
    headless: bool = True,
    asset_id: str | None = None,
) -> bool:
    
    if video_path and not os.path.exists(video_path):
        print(f"❌ [Playwright FB] Không tìm thấy file video: {video_path}")
        return False

    if not os.path.exists(SESSION_DIR):
        print(f"⚠️ [Playwright FB] Chưa có thư mục session tại {SESSION_DIR}. Hãy chạy save_login_session() trước!")
        return False

    url = (
        f"https://business.facebook.com/latest/composer?asset_id={asset_id}"
        if asset_id
        else "https://business.facebook.com/latest/composer"
    )

    with sync_playwright() as p:

        browser = _launch_browser(p, headless=headless, asset_id=asset_id)
        page = browser.new_page()

        try:
            print(f"🌐 [Playwright FB] Đang mở Meta Business Suite...")
            page.goto(url, timeout=60000, wait_until="domcontentloaded")
            time.sleep(5)

            # Nếu dừng ở trang trung gian business/loginpage, tự động bấm nút "Đăng nhập bằng Facebook"
            if "business/loginpage" in page.url:
                print("🔄 [Playwright FB] Phát hiện trang trung gian Business Login, đang tự bấm tiếp tục...")
                fb_login_btn = page.locator(
                    'div[role="button"]:has-text("Đăng nhập bằng Facebook"), '
                    'div[role="button"]:has-text("Log in with Facebook"), '
                    'button:has-text("Đăng nhập bằng Facebook"), '
                    'button:has-text("Log in with Facebook")'
                ).first
                if fb_login_btn.is_visible(timeout=5000):
                    fb_login_btn.click()
                    time.sleep(6)

            print(f"🔗 [Playwright FB] URL hiện tại: {page.url}")

            if "login" in page.url or "checkpoint" in page.url:
                page.screenshot(path="debug_fb_login.png")
                print(
                    "⚠️ [Playwright FB] Phiên đăng nhập hết hạn hoặc bị checkpoint! "
                    "Xem ảnh debug_fb_login.png và chạy lại save_login_session()."
                )
                return False

            # 1. Tìm ô nhập nội dung
            textbox = page.locator('[role="textbox"], div[contenteditable="true"]').first
            textbox.wait_for(state="visible", timeout=45000)

            # 2. Upload video nếu có
            if video_path:
                abs_video = os.path.abspath(video_path)
                print(f"📤 [Playwright FB] Đang bấm nút Thêm video và tải lên: {abs_video}")

                add_video_btn = page.locator(
                    'div[role="button"]:has-text("Thêm video"), '
                    'div[role="button"]:has-text("Add video"), '
                    'div[role="button"]:has-text("Thêm ảnh/video"), '
                    'div[role="button"]:has-text("Add photo/video"), '
                    '[aria-label*="video" i]'
                ).first
                add_video_btn.wait_for(state="visible", timeout=20000)

                with page.expect_file_chooser(timeout=15000) as fc_info:
                    add_video_btn.click()
                    time.sleep(1)
                    upload_from_pc = page.locator(
                        'div[role="menuitem"]:has-text("Tải lên từ máy tính"), '
                        'div[role="menuitem"]:has-text("Upload from desktop"), '
                        'span:has-text("Tải lên từ máy tính"), '
                        'span:has-text("Upload from desktop")'
                    ).first
                    if upload_from_pc.is_visible(timeout=2000):
                        upload_from_pc.click()

                file_chooser = fc_info.value
                file_chooser.set_files(abs_video)
                time.sleep(5)

            # 3. Điền và xác nhận nội dung caption khớp 100% trước khi đăng
            print("✍️ [Playwright FB] Đang điền và kiểm tra nội dung bài viết...")
            is_caption_valid = _fill_and_verify_caption(page, textbox, caption, max_retries=3)
            if not is_caption_valid:
                debug_img = f"debug_fb_caption_mismatch_{int(time.time())}.png"
                page.screenshot(path=debug_img)
                print(f"❌ [Playwright FB] Hủy đăng bài do nội dung không khớp sau 3 lần thử. Ảnh: {debug_img}")
                return False

            # 4. Tìm nút Đăng / Publish
            publish_btn = page.locator(
                'div[role="button"]:has-text("Đăng"), '
                'div[role="button"]:has-text("Publish"), '
                'button:has-text("Đăng"), '
                'button:has-text("Publish")'
            ).last
            publish_btn.wait_for(state="visible", timeout=30000)

            # Chờ video xử lý xong (nút Đăng hết bị disabled)
            max_wait_sec = 300 if video_path else 30
            waited = 0
            while waited < max_wait_sec:
                is_disabled = (
                    publish_btn.get_attribute("aria-disabled") == "true"
                    or publish_btn.is_disabled()
                )
                if not is_disabled:
                    break
                if waited % 10 == 0 and video_path:
                    print(f"⏳ [Playwright FB] Đang chờ video xử lý xong ({waited}s)...")
                time.sleep(2)
                waited += 2

            publish_btn.click()
            print("🚀 [Playwright FB] Đã bấm nút Đăng! Đang chờ hoàn tất...")

            page.wait_for_timeout(10000 if video_path else 6000)
            print("✅ [Playwright FB] Đăng bài thành công!")
            return True

        except Exception as e:
            debug_img = f"debug_fb_error_{int(time.time())}.png"
            page.screenshot(path=debug_img)
            print(f"❌ [Playwright FB] Lỗi: {e}")
            print(f"📸 Đã lưu ảnh chụp màn hình lỗi tại: {debug_img} (URL: {page.url})")
            return False
        finally:
            browser.close()

if __name__ == "__main__":
    # Theo Fanpage ID vào save_login_session("fanpage_id") để lưu session
    save_login_session("209090872447624")