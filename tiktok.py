import os
import math
import time
import requests

class TikTokChunkUploader:
    def __init__(self, access_token: str):
        self.access_token = access_token
        self.base_url = "https://open.tiktokapis.com/v2"

    def upload_video(
        self,
        file_name: str,
        title: str = "",
        privacy_level: str = "SELF_ONLY", # Đổi thành "PUBLIC_TO_EVERYONE" khi app đã duyệt
        chunk_size_mb: int = 10,
        max_retries: int = 3
    ) -> str:
        """
        Upload video từ thư mục root lên TikTok theo từng chunk.
        Trả về publish_id nếu thành công.
        """
        # 1. Xác định đường dẫn file tại thư mục root
        file_path = os.path.join(os.getcwd(), file_name)
        if not os.path.isfile(file_path):
            raise FileNotFoundError(f"Không tìm thấy file video tại: {file_path}")

        total_size = os.path.getsize(file_path)
        if total_size == 0:
            raise ValueError("File video rỗng (0 bytes).")

        # Tính toán kích thước chunk (TikTok yêu cầu từ 5MB - 64MB, trừ file < 5MB)
        min_chunk = 5 * 1024 * 1024
        max_chunk = 64 * 1024 * 1024
        desired_chunk = chunk_size_mb * 1024 * 1024

        if total_size <= min_chunk:
            chunk_size = total_size
        else:
            chunk_size = max(min_chunk, min(desired_chunk, max_chunk))

        total_chunk_count = math.ceil(total_size / chunk_size)
        print(f"File: {file_name} | Dung lượng: {total_size / (1024*1024):.2f} MB | Số chunk: {total_chunk_count}")

        # 2. BƯỚC 1: Khởi tạo phiên upload (Init)
        init_url = f"{self.base_url}/post/publish/video/init/"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json; charset=UTF-8"
        }
        payload = {
            "post_info": {
                "title": title,
                "privacy_level": privacy_level,
                "disable_duet": False,
                "disable_comment": False,
                "disable_stitch": False
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": total_size,
                "chunk_size": chunk_size,
                "total_chunk_count": total_chunk_count
            }
        }

        init_res = requests.post(init_url, json=payload, headers=headers, timeout=30)
        init_data = init_res.json()

        if init_res.status_code != 200 or init_data.get("error", {}).get("code") != "ok":
            raise RuntimeError(f"Lỗi khởi tạo TikTok API: {init_data}")

        upload_url = init_data["data"]["upload_url"]
        publish_id = init_data["data"]["publish_id"]
        print(f"Khởi tạo thành công! Publish ID: {publish_id}")

        # 3. BƯỚC 2: Đọc từng chunk và upload kèm cơ chế Retry
        with open(file_path, "rb") as f:
            for chunk_index in range(total_chunk_count):
                start = chunk_index * chunk_size
                chunk_data = f.read(chunk_size)
                current_length = len(chunk_data)
                end = start + current_length - 1

                put_headers = {
                    "Content-Type": "video/mp4",
                    "Content-Length": str(current_length),
                    "Content-Range": f"bytes {start}-{end}/{total_size}"
                }

                # Thử lại tối đa max_retries lần nếu mạng chập chờn
                for attempt in range(1, max_retries + 1):
                    try:
                        print(f"Đang đẩy chunk {chunk_index + 1}/{total_chunk_count} (bytes {start}-{end})...")
                        put_res = requests.put(
                            upload_url,
                            data=chunk_data,
                            headers=put_headers,
                            timeout=60
                        )

                        # 206: Upload chunk thành công, còn tiếp | 201 / 200: Hoàn tất chunk cuối
                        if put_res.status_code in (200, 201, 206):
                            break
                        else:
                            raise RuntimeError(f"HTTP {put_res.status_code}: {put_res.text}")

                    except Exception as e:
                        if attempt == max_retries:
                            raise RuntimeError(f"Upload thất bại tại chunk {chunk_index + 1} sau {max_retries} lần thử: {e}")
                        print(f"Lỗi chunk {chunk_index + 1} (lần {attempt}), thử lại sau 2s... ({e})")
                        time.sleep(2)

        print("Upload toàn bộ chunk hoàn tất 100%!")
        return publish_id

    def wait_until_published(self, publish_id: str, poll_interval: int = 5, timeout: int = 120):
        """
        Kiểm tra trạng thái TikTok xử lý video sau khi upload xong.
        """
        status_url = f"{self.base_url}/post/publish/status/fetch/"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json; charset=UTF-8"
        }
        start_time = time.time()

        while time.time() - start_time < timeout:
            res = requests.post(status_url, json={"publish_id": publish_id}, headers=headers, timeout=15)
            data = res.json()

            if data.get("error", {}).get("code") != "ok":
                raise RuntimeError(f"Lỗi kiểm tra trạng thái: {data}")

            status = data["data"]["status"]
            print(f"Trạng thái xử lý trên TikTok: {status}")

            if status == "PUBLISH_COMPLETE":
                print("Video đã được đăng thành công lên kênh!")
                return data["data"]
            elif status == "FAILED":
                fail_reason = data["data"].get("fail_reason", "Không rõ nguyên nhân")
                raise RuntimeError(f"TikTok từ chối đăng video. Lý do: {fail_reason}")

            time.sleep(poll_interval)

        raise TimeoutError("Quá thời gian chờ TikTok xử lý video.")


# --- VÍ DỤ SỬ DỤNG ---
if __name__ == "__main__":
    ACCESS_TOKEN = "YOUR_TIKTOK_ACCESS_TOKEN"
    VIDEO_FILE = "video_doc.mp4" # Đặt file này ở thư mục root chạy script

    uploader = TikTokChunkUploader(access_token=ACCESS_TOKEN)

    try:
        # 1. Upload video theo chunk
        pub_id = uploader.upload_video(
            file_name=VIDEO_FILE,
            title="Video kích thước đứng upload từ Python #python #automation",
            privacy_level="SELF_ONLY" # Giữ SELF_ONLY nếu app chưa duyệt Public
        )

        # 2. Chờ TikTok render và xác nhận đăng thành công
        uploader.wait_until_published(publish_id=pub_id)

    except Exception as err:
        print(f"Có lỗi xảy ra: {err}")