import json
import os
import requests
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from functions.rest_api import send_telegram_message

FB_APP_ID = "29401134772914176"
FB_APP_SECRET = "36996f8611a7eecb621b8b271845743c"
FB_PAGE_IDS = ["500307680077795", "209090872447624"]
FB_API_VERSION = "v27.0"
FB_WARN_DAYS = 10
FB_MAX_CHUNK_SIZE = 2 * 1024 * 1024  # Giới hạn tối đa 8MB mỗi lần gửi để tránh write timeout
FB_MAX_CHUNK_RETRIES = 3             # Thử lại tối đa 3 lần nếu 1 chunk bị rớt mạng

# Luôn trỏ tới <project_root>/dataset/facbook_token_list.json dựa theo vị trí file functions/facebook.py
BASE_DIR = Path(__file__).resolve().parent.parent
FB_LONG_TOKEN_FILES = str(BASE_DIR / "dataset" / "facbook_token_list.json")

def _notify_token_warning(message: str) -> None:
    """Thông báo khi token sắp hết hạn hoặc chưa có file token."""
    send_telegram_message(message)

def _handle_fb_api_error(result: dict | None, page_id: str, page_name: str) -> None:
    """Kiểm tra và gửi cảnh báo Telegram nếu Page Token bị vô hiệu hóa (OAuth code 190)."""
    if not isinstance(result, dict):
        return
    error_info = result.get("error", {})
    if isinstance(error_info, dict) and error_info.get("code") == 190:
        _notify_token_warning(
            f"🚨 <b>Facebook Page Token mất hiệu lực (Error 190)</b>\n"
            f"• Page: <b>{page_name}</b> (<code>{page_id}</code>)\n"
            f"• Lý do: {error_info.get('message', 'Token không hợp lệ')}\n"
            f"• Hãy lấy lại <code>FB_SHORT_USER_TOKEN</code> và chạy <code>python functions/facebook.py</code>."
        )

def save_long_lived_user_token(
    short_user_token,
    output_file: str = FB_LONG_TOKEN_FILES,
) -> dict | None:
    """
    Đổi FB_SHORT_USER_TOKEN sang Long-lived User Token, lấy luôn danh sách Page + Page Token và lưu ra JSON.
    """

    if not short_user_token:
        return None

    url = f"https://graph.facebook.com/{FB_API_VERSION}/oauth/access_token"
    params = {
        "grant_type": "fb_exchange_token",
        "client_id": FB_APP_ID,
        "client_secret": FB_APP_SECRET,
        "fb_exchange_token": short_user_token,
    }

    try:
        response = requests.get(url, params=params, timeout=30)
        data = response.json()

        if not response.ok or "access_token" not in data:
            print(f"❌ Lỗi lấy Long-lived User Token ({response.status_code}):", data)
            return None

        long_user_token = data["access_token"]
        now = datetime.now(timezone.utc)
        expires_in = int(data.get("expires_in", 60 * 24 * 3600))
        expires_at = now + timedelta(seconds=expires_in)

        # Lấy luôn danh sách tất cả Page + Page Access Token từ Long-lived User Token
        pages_list = []
        acc_res = requests.get(
            f"https://graph.facebook.com/{FB_API_VERSION}/me/accounts",
            params={"access_token": long_user_token, "limit": 100},
            timeout=30,
        )
        acc_data = acc_res.json()
        if acc_res.ok and "data" in acc_data:
            for p in acc_data["data"]:
                pages_list.append({
                    "id": str(p.get("id", "")),
                    "name": p.get("name", ""),
                    "access_token": p.get("access_token", ""),
                })
        else:
            print(f"⚠️ Đã lấy được User Token nhưng lỗi lấy danh sách Page ({acc_res.status_code}):", acc_data)

        payload = {
            "long_lived_user_token": long_user_token,
            "token_type": data.get("token_type", "bearer"),
            "expires_in": expires_in,
            "created_at": now.isoformat(),
            "expires_at": expires_at.isoformat(),
            "pages": pages_list,
        }

        target_path = Path(output_file)
        target_path.parent.mkdir(parents=True, exist_ok=True)

        with open(target_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

        print(f"✅ Đã lưu Token vào '{target_path}' (hết hạn: {expires_at.isoformat()})")
        print(f"📋 Tìm thấy {len(pages_list)} Fanpage:")
        for idx, p in enumerate(pages_list, start=1):
            print(f"   {idx}. {p['name']}  -->  ID: {p['id']}")

        return payload

    except requests.exceptions.RequestException as e:
        print("❌ Lỗi kết nối HTTP:", e)
        return None
    except ValueError:
        print("❌ Phản hồi không phải JSON.")
        return None

def load_permanent_page_tokens(
    page_ids: list[str] | str | None = None,
    token_file: str = FB_LONG_TOKEN_FILES,
) -> list[dict]:
    """
    Đọc danh sách Page kèm Page Access Token vĩnh viễn từ file JSON.
    - page_ids: truyền list ID (vd ["id1", "id2"]), 1 ID chuỗi, hoặc None để dùng FB_PAGE_IDS.
    - Trả về danh sách dict hợp lệ: [{"id": ..., "name": ..., "access_token": ...}, ...]
    """
    path = Path(token_file)
    if not path.is_file():
        _notify_token_warning(
            f"⚠️ Không tìm thấy '{token_file}'. Hãy lấy FB_SHORT_USER_TOKEN mới và chạy <code>python functions/facebook.py</code>."
        )
        return []

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        print(f"❌ Lỗi đọc file '{token_file}':", e)
        return []

    pages = data.get("pages")
    if not isinstance(pages, list) or not pages:
        _notify_token_warning(
            f"⚠️ File '{token_file}' chưa có danh sách 'pages'. Hãy chạy lại <code>python functions/facebook.py</code>."
        )
        return []

    # Chuẩn hóa danh sách ID cần lấy (ưu tiên tham số truyền vào -> FB_PAGE_IDS -> Page đầu tiên)
    if page_ids is None:
        raw_ids = FB_PAGE_IDS if "FB_PAGE_IDS" in globals() else []
        target_ids = [str(pid).strip() for pid in raw_ids if str(pid).strip()]
    elif isinstance(page_ids, str):
        target_ids = [page_ids.strip()] if page_ids.strip() else []
    else:
        target_ids = [str(pid).strip() for pid in page_ids if str(pid).strip()]

    if not target_ids:
        first_page = pages[0]
        if first_page.get("access_token"):
            return [first_page]
        return []

    selected_pages: list[dict] = []
    for target_id in target_ids:
        matched = next((p for p in pages if str(p.get("id", "")).strip() == target_id), None)
        if not matched:
            print(f"⚠️ Không tìm thấy Page ID '{target_id}' trong '{token_file}'.")
            continue
        if not matched.get("access_token"):
            print(f"⚠️ Page '{matched.get('name', target_id)}' ({target_id}) bị thiếu 'access_token'.")
            continue
        selected_pages.append(matched)

    if not selected_pages:
        _notify_token_warning(
            f"⚠️ Không lấy được Page Access Token hợp lệ nào từ '{token_file}' cho các ID: {', '.join(target_ids)}."
        )

    return selected_pages

def post_youtube_link_to_page(
    title: str,
    description: str,
    youtube_url: str,
    page_ids: list[str] | str | None = None,
    token_file: str = FB_LONG_TOKEN_FILES,
) -> list[dict]:
    """
    Đăng bài kèm link YouTube lên một hoặc nhiều Fanpage dùng Page Token vĩnh viễn.
    - page_ids: truyền list ID (vd ["id1", "id2"]), 1 ID chuỗi, hoặc None để dùng FB_PAGE_IDS.
    - Trả về danh sách dict kết quả của các Page đăng thành công.
    """
    selected_pages = load_permanent_page_tokens(page_ids=page_ids, token_file=token_file)
    if not selected_pages:
        return []

    message = f"{title}\n\n{description}".strip()
    results: list[dict] = []

    for page in selected_pages:
        page_id = str(page["id"])
        page_name = page.get("name", page_id)
        page_token = page["access_token"]

        url = f"https://graph.facebook.com/{FB_API_VERSION}/{page_id}/feed"
        payload = {
            "access_token": page_token,
            "message": message,
            "link": youtube_url,
        }

        try:
            response = requests.post(url, data=payload, timeout=30)
            result = response.json()

            if response.ok and "id" in result:
                full_post_id = str(result["id"])
                post_only_id = full_post_id.split("_", 1)[1] if "_" in full_post_id else full_post_id
                post_url = f"https://www.facebook.com/{page_id}/posts/{post_only_id}"
                print(f"✅ [{page_name}] Đăng bài kèm link thành công! 🔗 {post_url}")
                results.append({
                    "page_id": page_id,
                    "page_name": page_name,
                    "id": full_post_id,
                    "url": post_url,
                })
            else:
                print(f"❌ [{page_name}] Lỗi API ({response.status_code}):", result)
                error_info = result.get("error", {}) if isinstance(result, dict) else {}
                if error_info.get("code") == 190:
                    _notify_token_warning(
                        f"🚨 <b>Facebook Page Token mất hiệu lực (Error 190)</b>\n"
                        f"• Page: <b>{page_name}</b> (<code>{page_id}</code>)\n"
                        f"• Lý do: {error_info.get('message', 'Token không hợp lệ')}\n"
                        f"• Hãy lấy lại <code>FB_SHORT_USER_TOKEN</code> và chạy <code>python functions/facebook.py</code>."
                    )

        except requests.exceptions.RequestException as e:
            print(f"❌ [{page_name}] Lỗi kết nối HTTP khi đăng bài:", e)
        except ValueError:
            print(f"❌ [{page_name}] Phản hồi không phải JSON khi đăng bài.")

    return results

def upload_video_to_single_page(
    file_path: Path,
    page_id: str,
    page_name: str,
    page_token: str,
    title: str = "",
    description: str = "",
) -> dict | None:
    """Upload file video lớn lên 1 Fanpage cụ thể theo 3 pha start -> transfer -> finish có retry."""
    video_url = f"https://graph-video.facebook.com/{FB_API_VERSION}/{page_id}/videos"
    file_size = file_path.stat().st_size

    try:
        # 1. Pha START
        start_res = requests.post(
            video_url,
            data={
                "access_token": page_token,
                "upload_phase": "start",
                "file_size": file_size,
            },
            timeout=(15, 60),
        )
        start_data = start_res.json()
        if not start_res.ok or "upload_session_id" not in start_data:
            print(f"❌ [{page_name}] Lỗi pha start ({start_res.status_code}):", start_data)
            _handle_fb_api_error(start_data, page_id, page_name)
            return None

        session_id = start_data["upload_session_id"]
        video_id = start_data.get("video_id")
        start_offset = int(start_data["start_offset"])
        end_offset = int(start_data["end_offset"])

        # 2. Pha TRANSFER theo từng chunk nhỏ (tối đa FB_MAX_CHUNK_SIZE) + Retry
        with open(file_path, "rb") as f:
            while start_offset < end_offset:
                chunk_end = min(end_offset, start_offset + FB_MAX_CHUNK_SIZE)
                f.seek(start_offset)
                chunk_data = f.read(chunk_end - start_offset)

                transfer_data = None
                for attempt in range(1, FB_MAX_CHUNK_RETRIES + 1):
                    try:
                        transfer_res = requests.post(
                            video_url,
                            data={
                                "access_token": page_token,
                                "upload_phase": "transfer",
                                "upload_session_id": session_id,
                                "start_offset": start_offset,
                            },
                            files={"video_file_chunk": (file_path.name, chunk_data, "application/octet-stream")},
                            timeout=(15, 300),
                        )
                        transfer_data = transfer_res.json()
                        if transfer_res.ok and "start_offset" in transfer_data:
                            break

                        print(
                            f"\n⚠️ [{page_name}] Lỗi phản hồi chunk offset {start_offset} "
                            f"(lần {attempt}/{FB_MAX_CHUNK_RETRIES}, HTTP {transfer_res.status_code}): {transfer_data}"
                        )
                        _handle_fb_api_error(transfer_data, page_id, page_name)
                        transfer_data = None
                    except requests.exceptions.RequestException as e:
                        print(
                            f"\n⚠️ [{page_name}] Rớt mạng/timeout tại offset {start_offset} "
                            f"(lần {attempt}/{FB_MAX_CHUNK_RETRIES}): {e}"
                        )
                        transfer_data = None

                    if attempt < FB_MAX_CHUNK_RETRIES:
                        time.sleep(3 * attempt)

                if not transfer_data:
                    print(f"❌ [{page_name}] Dừng upload vì thất bại sau {FB_MAX_CHUNK_RETRIES} lần thử tại offset {start_offset}.")
                    return None

                new_start = int(transfer_data["start_offset"])
                new_end = int(transfer_data["end_offset"])
                percent = min(100.0, round(new_start * 100 / file_size, 1))
                print(f"\r⏳ FaceBook [{page_name}] Tiến độ upload: {percent}%", end="", flush=True)
                start_offset = new_start
                end_offset = new_end

            print()

        # 3. Pha FINISH
        clean_title = (title or "").strip()
        clean_desc = (description or "").strip()
        combined_text = "\n\n".join(part for part in (clean_title, clean_desc) if part)

        finish_payload = {
            "access_token": page_token,
            "upload_phase": "finish",
            "upload_session_id": session_id,
        }
        if clean_title:
            finish_payload["title"] = clean_title
        if combined_text:
            finish_payload["description"] = combined_text

        finish_res = requests.post(
            video_url,
            data=finish_payload,
            timeout=(15, 120),
        )
        finish_data = finish_res.json()
        if not finish_res.ok or not finish_data.get("success"):
            print(f"❌ [{page_name}] Lỗi pha finish ({finish_res.status_code}):", finish_data)
            _handle_fb_api_error(finish_data, page_id, page_name)
            return None

        final_video_id = str(video_id or finish_data.get("id") or "")
        post_url = f"https://www.facebook.com/{page_id}/videos/{final_video_id}" if final_video_id else ""
        print(f"✅ FaceBook [{page_name}] Upload video thành công!")
        if post_url:
            print(f"🔗 Link video: {post_url}")

        return {
            "page_id": page_id,
            "page_name": page_name,
            "id": final_video_id,
            "url": post_url,
        }

    except requests.exceptions.RequestException as e:
        print(f"❌ [{page_name}] Lỗi kết nối HTTP khi upload video:", e)
        return None
    except ValueError:
        print(f"❌ [{page_name}] Phản hồi không phải JSON khi upload video.")
        return None

def upload_video_chunked_to_page(
    video_path: str,
    title: str = "",
    description: str = "",
    page_ids: list[str] | str | None = None,
    token_file: str = FB_LONG_TOKEN_FILES,
) -> list[dict]:
    """
    Upload file video lớn lên một hoặc nhiều Facebook Page dùng Page Token vĩnh viễn.
    - page_ids: truyền list ID (vd ["id1", "id2"]), 1 ID chuỗi, hoặc None để dùng FB_PAGE_IDS.
    - Trả về danh sách dict kết quả của các Page upload thành công.
    """
    file_path = Path(video_path)
    if not file_path.is_file():
        print(f"❌ Không tìm thấy file video: {file_path}")
        return []

    selected_pages = load_permanent_page_tokens(page_ids=page_ids, token_file=token_file)
    if not selected_pages:
        return []

    results: list[dict] = []
    for page in selected_pages:
        page_id = str(page["id"])
        page_name = page.get("name", page_id)
        page_token = page["access_token"]

        res = upload_video_to_single_page(
            file_path=file_path,
            page_id=page_id,
            page_name=page_name,
            page_token=page_token,
            title=title,
            description=description,
        )
        if res:
            results.append(res)

    return results
