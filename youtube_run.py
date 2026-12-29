import time
import random
from pathlib import Path
import requests
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
from playwright_stealth import Stealth

API_URL = "https://xemtruyenmoi.com/wp-json/lmh-story/v1/youtube-links"
IS_SHORT = False   # Đổi thành True nếu muốn lấy yb_short_url
PER_PAGE = 5       # Số lượng video muốn lấy mỗi lần chạy

# Thư mục lưu cookie, lịch sử, phiên duyệt web (giống profile Chrome thật)
USER_DATA_DIR = Path("./chrome_profile")

def load_videos(is_short: bool = False, per_page: int = 5) -> list[dict]:
    """Lấy danh sách video từ WordPress REST API."""
    params = {"per_page": per_page}
    if is_short:
        params["short"] = 1

    try:
        resp = requests.get(API_URL, params=params, timeout=15)
        resp.raise_for_status()
        payload = resp.json()

        if payload.get("success") and isinstance(payload.get("data"), list):
            # Lọc chỉ giữ lại các bản ghi có url hợp lệ
            return [item for item in payload["data"] if item.get("url")]
        return []
    except Exception as e:
        print(f"Lỗi khi gọi API lấy danh sách video: {e}")
        return []

def random_mouse_move(page):
    """Di chuyển chuột ngẫu nhiên giống người dùng thật."""
    x = random.randint(150, 1100)
    y = random.randint(150, 600)
    steps = random.randint(10, 25)  # Di chuyển mượt qua nhiều bước nhỏ
    page.mouse.move(x, y, steps=steps)

def simulate_human_watching(page, duration: float):
    """Mô phỏng hành vi xem video trong khoảng thời gian duration (giây)."""
    start_time = time.time()
    while (time.time() - start_time) < duration:
        # Chờ một khoảng thời gian ngẫu nhiên trước khi làm hành động tiếp theo
        remaining = duration - (time.time() - start_time)
        sleep_chunk = min(random.uniform(15, 40), max(1, remaining))
        time.sleep(sleep_chunk)

        if (time.time() - start_time) >= duration:
            break

        # Chọn ngẫu nhiên một hành động nhỏ
        action = random.choice(["move_mouse", "scroll_down", "scroll_up", "idle"])

        try:
            if action == "move_mouse":
                random_mouse_move(page)
            elif action == "scroll_down":
                # Cuộn xuống đọc mô tả / bình luận
                page.mouse.wheel(0, random.randint(200, 600))
                time.sleep(random.uniform(1.5, 4.0))
            elif action == "scroll_up":
                # Cuộn ngược lên xem lại video
                page.mouse.wheel(0, -random.randint(200, 600))
                time.sleep(random.uniform(1.0, 2.5))
            # Nếu action == "idle" thì chỉ ngồi xem yên tĩnh
        except Exception:
            pass

def watch_video(page, index: int, url: str, chapter_name: str = ""):
    title = f"Video {index}" + (f" - {chapter_name}" if chapter_name else "")
    # Random từ 1 đến 3 phút (đổi sang giây)
    duration = random.uniform(1, 3) * 60
    print(f"Đang mở: {title} ({url}) - Thời lượng: {duration:.1f}s")

    try:
        page.goto(url, wait_until="load", timeout=60000)
        page.wait_for_selector("video", timeout=20000)
        time.sleep(random.uniform(2.5, 5.0))

        # Kiểm tra nếu hiện lỗi "Something went wrong"
        if page.locator("text=Something went wrong").is_visible():
            print(f"Video bị lỗi phát, thử tải lại trang: {title}")
            page.reload(wait_until="load", timeout=60000)
            time.sleep(random.uniform(3.0, 5.0))

        # Di chuột vào vùng video và bấm Play nếu bị tạm dừng
        random_mouse_move(page)
        is_paused = page.evaluate(
            """() => {
                const v = document.querySelector('video');
                return v ? v.paused : true;
            }"""
        )
        if is_paused:
            play_btn = page.locator(".ytp-play-button")
            if play_btn.count() > 0:
                play_btn.first.click()
            else:
                page.keyboard.press("k")

        # Mô phỏng xem video tự nhiên thay vì time.sleep(duration) cứng nhắc
        simulate_human_watching(page, duration)

        # Nghỉ ngẫu nhiên giữa các video
        pause_between = random.uniform(3.0, 8.0)
        print(f"Hoàn thành: {title}. Nghỉ {pause_between:.1f}s trước video tiếp.")
        time.sleep(pause_between)

    except PlaywrightTimeoutError:
        print(f"Quá thời gian tải trang: {title}")
    except Exception as e:
        print(f"Lỗi khi xử lý {title}: {e}")

def main():
    videos = load_videos(is_short=IS_SHORT, per_page=PER_PAGE)
    if not videos:
        print("Danh sách video trống hoặc lỗi khi gọi API.")
        return

    # Xáo trộn ngẫu nhiên thứ tự danh sách video trước khi xem
    random.shuffle(videos)

    print(f"Đã lấy và xáo trộn {len(videos)} video từ API (short={IS_SHORT}, per_page={PER_PAGE}):")
    for idx, item in enumerate(videos, start=1):
        print(f"  {idx}. {item.get('chapter_name', 'Không tên')} - {item['url']}")

    USER_DATA_DIR.mkdir(parents=True, exist_ok=True)

    with Stealth().use_sync(sync_playwright()) as p:
        # Dùng launch_persistent_context để lưu cookie & lịch sử duyệt web
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA_DIR),
            channel="chrome",  # Dùng Chrome thật có đủ codec
            headless=True,
            viewport={"width": 1280, "height": 720},
            args=[
                "--mute-audio",
                "--autoplay-policy=no-user-gesture-required",
                "--disable-blink-features=AutomationControlled",
            ],
        )

        # Lấy trang mặc định đã mở sẵn hoặc tạo mới
        page = context.pages[0] if context.pages else context.new_page()

        # Có thể ghé trang chủ YouTube trước khi vào video đầu tiên cho tự nhiên
        try:
            page.goto("https://www.youtube.com", wait_until="load", timeout=60000)
            time.sleep(random.uniform(3.0, 6.0))
            random_mouse_move(page)
        except Exception:
            pass

        # Dùng enumerate(..., start=1) để tự tạo index + 1
        for index, item in enumerate(videos, start=1):
            watch_video(
                page,
                index,
                item["url"],
                item.get("chapter_name", ""),
            )

        context.close()
        print("Đã hoàn tất toàn bộ danh sách.")


if __name__ == "__main__":
    main()