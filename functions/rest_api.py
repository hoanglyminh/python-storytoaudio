import requests
from requests.auth import HTTPBasicAuth
import html

from constants import WP_API_URL, WP_USER, WP_APP_PASSWORD, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from functions.utils import sanitize_filename, clean_content

def notify_and_exit(message: str, display: bool = False) -> None:
    if display:
        print(message)
    else:
        send_telegram_message(message)
    raise SystemExit(1)

def send_telegram_message(message):
    """Gửi tin nhắn thông báo qua Telegram."""
    if not TELEGRAM_BOT_TOKEN or TELEGRAM_BOT_TOKEN == "YOUR_BOT_TOKEN":
        print("⚠️ Chưa cấu hình Telegram Bot Token.")
        return False

    api_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "HTML" # Cho phép dùng thẻ HTML như <b>, <i> để làm đẹp tin nhắn
    }

    try:
        response = requests.post(api_url, json=payload, timeout=10)
        response.raise_for_status()
        print(message)
        return True
    except requests.exceptions.RequestException as e:
        print(f"❌ Lỗi khi gửi tin nhắn Telegram: {e}")
        return False

def send_telegram_photo(image_path, caption=""):
    """
    Gửi ảnh kèm thông báo qua Telegram.
    """
    if not TELEGRAM_BOT_TOKEN or TELEGRAM_BOT_TOKEN == "YOUR_BOT_TOKEN":
        return False

    api_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    
    try:
        with open(image_path, 'rb') as photo_file:
            files = {'photo': photo_file}
            data = {
                'chat_id': TELEGRAM_CHAT_ID,
                'caption': caption,
                'parse_mode': 'HTML'
            }
            response = requests.post(api_url, data=data, files=files, timeout=15)
            response.raise_for_status()
            return True
    except Exception as e:
        print(f"❌ Lỗi khi gửi ảnh Telegram: {e}")
        return False

def wp_get_chapter_data(url: str):
    """
    Lấy dữ liệu từ URL JSON của truyện.

    Returns: Trả về tên chương, nội dung chương, ID truyện và số chương hiện tại.
        - clean_chapter_name
        - output_content: str => trả về text được bỏ hết các cấu trúc tag html...
        - story_id
        - chapter_number
    """

    if not url:
        return None, None, None, None
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
    }
    try:
        res = requests.get(url, headers=headers, timeout=10)
        res.raise_for_status()
        data = res.json()

        raw_name = data.get("chapter_name", "no_chapter")
        unescaped_name = html.unescape(str(raw_name))
        clean_chapter_name = sanitize_filename(unescaped_name)

        raw_content = data.get("content", "")
        output_content = clean_content(raw_content)

        story_id = data.get("story_id", None)

        chapter_number = data.get("chapter_number", None)

        return clean_chapter_name, output_content, story_id, chapter_number

    except Exception as e:
        print(f"❌ Lỗi tải dữ liệu JSON: {e}")
        return None, None, None, None

def wp_get_posts(limit:int=10):
    """
    Gọi API để lấy danh sách bài viết từ WordPress.
    """

    api_url = f"{WP_API_URL}/wp/v2/posts"

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Content-Type": "application/json",
    }

    try:
        response = requests.get(api_url, headers=headers, timeout=15, params={"per_page": limit})

        # Kiểm tra mã trạng thái HTTP (200 OK)
        response.raise_for_status()

        res_data = response.json()

        if isinstance(res_data, list):
            return res_data  # Trả về trực tiếp list chứa các bài viết

        return []

    except requests.exceptions.RequestException as e:
        print(f"❌ Lỗi khi gọi WordPress API: {e}")
        if e.response is not None:
            print(f"   Mã lỗi HTTP: {e.response.status_code}")
            print(f"   Chi tiết phản hồi từ Server: {e.response.text}")
        return []

def wp_get_list_story(is_short: bool = False):
    """
    Gọi API để lấy danh sách truyện từ WordPress.
    """

    api_url = f"{WP_API_URL}/lmh-story/v1/list-stories"

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Content-Type": "application/json",
    }

    params = {"type": "short"} if is_short else None

    try:
        response = requests.get(api_url, headers=headers, params=params, timeout=15)

        # Kiểm tra mã trạng thái HTTP (200 OK)
        response.raise_for_status()

        res_data = response.json()

        if res_data.get("success") and isinstance(res_data.get("data"), list):
            return res_data["data"]  # Trả về trực tiếp list chứa các truyện

        return []

    except requests.exceptions.RequestException as e:
        print(f"❌ Lỗi khi gọi WordPress API: {e}")
        if e.response is not None:
            print(f"   Mã lỗi HTTP: {e.response.status_code}")
            print(f"   Chi tiết phản hồi từ Server: {e.response.text}")
        return []

def update_link_youtube_to_wp(
    story_id: int | str,
    chapter_number: int | str, 
    youtube_url: str | None = None,
    yb_short_url: str | None = None,
) -> bool:
    """
    Gửi yêu cầu POST tới WordPress API để cập nhật đường dẫn YouTube cho chương truyện.

    Param:
        story_id: ID của truyện (ví dụ: 123 hoặc "123")
        chapter_number: Số chương (ví dụ: 1 hoặc "1")
        youtube_url: Link video YouTube vừa upload

    Returns: True nếu cập nhật thành công, False nếu thất bại
    """
    api_url = f"{WP_API_URL}/lmh-story/v1/update-youtube-url"

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Content-Type": "application/json",
    }

    # Dữ liệu truyền vào Body dạng JSON
    payload = {
        "story_id": story_id,
        "chapter_number": chapter_number,
    }

    if youtube_url:
        payload["youtube_url"] = youtube_url.strip()
    if yb_short_url:
        payload["yb_short_url"] = yb_short_url.strip()

    if "youtube_url" not in payload and "yb_short_url" not in payload:
        print(
            "⚠️ Cần truyền ít nhất youtube_url hoặc yb_short_url để cập nhật lên WP."
        )
        return False

    try:
        response = requests.post(
            api_url,
            json=payload,
            headers=headers,
            timeout=15
        )
        # Kiểm tra mã trạng thái HTTP (200 OK)
        response.raise_for_status()
        print(
            f"✅ Đã cập nhật WP thành công cho Story ID {story_id} - Chương"
            f" {chapter_number} ({list(payload.keys())})!"
        )
        return True

    except requests.exceptions.RequestException as e:
        print(f"❌ Lỗi khi gọi WordPress API: {e}")
        if e.response is not None:
            print(f"   Mã lỗi HTTP: {e.response.status_code}")
            print(f"   Chi tiết phản hồi từ Server: {e.response.text}")
        return False

def post_story_to_wp(title:str, content:str, categories=[40], status:str = 'publish')->bool:
    """
    Đăng bài viết lên website WP
    Params:
        title: str
        content: str
        status: str
            'publish' để đăng luôn, hoặc 'draft' để lưu nháp kiểm duyệt
        categories: list[int]
            [cat_id_1,cat_id_2] danh sách chuyên mục trên WordPress của bạn
    Returns: bool
    """
    payload = {
        'title': title,
        'content': content,
        'status': status,
        'categories': categories,
    }
    response = requests.post(
        f"{WP_API_URL}/wp/v2/posts",
        json=payload,
        auth=HTTPBasicAuth(WP_USER, WP_APP_PASSWORD),
    )
    if response.status_code == 201:
        print(f"\n✅ Đăng truyện: {title} lên WP thành công!")
        return True
    else:
        print(f'\n❌ Lỗi đăng bài: {response.text}')
        return False

def wp_get_youtube_links(is_short: bool = False, per_page: int = 5) -> list[dict]:
    """
    Lấy danh sách url youtube từ WordPress REST API.
    Args:
        is_short: True (lấy link short) | False (lấy link full)
    Returns: []
    """

    api_url = f"{WP_API_URL}/lmh-story/v1/youtube-links"
    params = {"per_page": per_page}

    if is_short:
        params["short"] = 1
    try:
        resp = requests.get(api_url, params=params, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("success") and isinstance(payload.get("data"), list):
            # Lọc chỉ giữ lại các bản ghi có url hợp lệ
            return [item for item in payload["data"] if item.get("url")]
        return []
    except Exception as e:
        print(f"Lỗi khi gọi API lấy danh sách video: {e}")
        return []
