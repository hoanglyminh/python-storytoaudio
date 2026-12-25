import os
import time
import socket
from http.client import RemoteDisconnected
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from googleapiclient.errors import HttpError

from constants import FOLDER_DATA, SCOPES_YOUTUBE

def get_authenticated_service(token_file:str="token.json", client_secret_file:str="client_secret.json"):
    """
    Xác thực OAuth 2.0 và lưu token để tái sử dụng
    """
    creds = None

    os.makedirs(FOLDER_DATA, exist_ok=True)

    token_path = os.path.join(FOLDER_DATA, token_file)
    client_secret_path = os.path.join(FOLDER_DATA, client_secret_file)

    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES_YOUTUBE)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(client_secret_path):
                raise FileNotFoundError(
                    f"❌ Không tìm thấy file '{client_secret_path}'. "
                    f"Vui lòng copy file client_secret.json vào thư mục '{FOLDER_DATA}'!"
                )

            flow = InstalledAppFlow.from_client_secrets_file(
                client_secret_path, SCOPES_YOUTUBE
            )
            creds = flow.run_local_server(port=0)

        with open(token_path, "w", encoding="utf-8") as token:
            token.write(creds.to_json())

    return build("youtube", "v3", credentials=creds)

def upload_video_to_youtube(
    video_file, 
    title, 
    description="", 
    category_id="22", 
    privacy_status="private",
    playlist_id="",
    tags=None,
    max_retries=5
):
    """
    Upload file MP4 lên YouTube và tự động thêm vào Playlist.
    - privacy_status: 'private', 'unlisted', hoặc 'public'
    - category_id: '22' là People & Blogs (mặc định)
    """

    if not os.path.exists(video_file):
        print(f"❌ File video không tồn tại: {video_file}")
        return None

    if not title:
        print("❌ Title không được để trống!")
        return None

    try:
        youtube = get_authenticated_service()

        video_tags = tags if tags is not None else ["audiobook", "novel", "truyen"]

        body = {
            "snippet": {
                "title": title,
                "description": description,
                "tags": video_tags,
                "categoryId": category_id,
            },
            "status": {
                "privacyStatus": privacy_status,
                "selfDeclaredMadeForKids": False,
            },
        }

        CHUNK_SIZE = 2 * 1024 * 1024  # Kích thước upload 2Mb
        media = MediaFileUpload(
            video_file, chunksize=CHUNK_SIZE, resumable=True, mimetype="video/*"
        )

        request = youtube.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
        )

        response = None
        retry_count = 0
        backoff = 2  # Thời gian chờ ban đầu (giây)

        print(f"🚀 Bắt đầu upload: {os.path.basename(video_file)}")

        # 1. Vòng lặp upload kèm retry tự động khi rớt mạng/nghẽn buffer
        while response is None:
            try:
                status, response = request.next_chunk()
                if status:
                    print(f"\r⏳ Tiến độ upload lên Youtube: {int(status.progress() * 100)}%", end="", flush=True)
                    time.sleep(0.5)  # Nghỉ nhẹ tránh tràn socket buffer

                # Reset số lần retry khi gửi thành công 1 chunk
                retry_count = 0
                backoff = 2
            except (OSError, socket.error, RemoteDisconnected, HttpError) as e:
                is_server_error = isinstance(e, HttpError) and e.resp.status in [500, 502, 503, 504]
                is_network_error = isinstance(e, (OSError, socket.error, RemoteDisconnected))
                if is_network_error or is_server_error:
                    retry_count += 1
                    if retry_count > max_retries:
                        print(f"\n❌ Đã thử lại quá {max_retries} lần nhưng thất bại. Lỗi: {e}")
                        return None
                    print(f"\n⚠️ Gián đoạn kết nối/nghẽn buffer: {e}")
                    print(f"🔄 Đang thử lại lần {retry_count}/{max_retries} sau {backoff}s...")
                    time.sleep(backoff)
                    backoff *= 2  # Exponential backoff
                else:
                    raise e  # Lỗi dữ liệu/auth (4xx) thì ngắt để báo lỗi chính xác

        if response is not None:

            print(f"\r⏳ Tiến độ upload lên Youtube: 100%")
            video_id = response.get("id")
            video_url = f"https://www.youtube.com/watch?v={video_id}"
            print(f"\n✅ Upload video lên Youtube thành công! URL Video: {video_url}")

            # 2. Bọc riêng luồng thêm vào Playlist (để lỗi playlist không làm mất kết quả upload video)
            if playlist_id:
                try:
                    youtube.playlistItems().insert(
                        part="snippet",
                        body={
                            "snippet": {
                                "playlistId": playlist_id,
                                "resourceId": {
                                    "kind": "youtube#video",
                                    "videoId": video_id,
                                },
                            }
                        },
                    ).execute()
                    print(f"📂 Đã thêm video vào Playlist ID: {playlist_id}")
                except Exception as pl_err:
                    print(f"⚠️ Video đã upload thành công nhưng KHÔNG THỂ thêm vào Playlist: {pl_err}")

            return video_url
    
    except Exception as e:
        print(f"❌ Lỗi trong quá trình upload YouTube: {e}")
        return None