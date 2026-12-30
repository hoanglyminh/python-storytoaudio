# 🚀 WordPress Auto-Video & Multi-Platform Publisher

Một công cụ tự động hóa quy trình sản xuất và phân phối nội dung đa nền tảng (End-to-End Content Automation). Ứng dụng tự động lấy bài viết mới từ website WordPress, chuyển đổi văn bản thành giọng nói (TTS), dựng thành video hoàn chỉnh, tự động tải lên YouTube và đăng bài kèm video lên Facebook Fanpage thông qua Playwright.

## Cài đặt các module cần dùng

```
pip install -r requirements.txt
```

---

## Chạy Lướt Youtube

Xem Video full với các tham số mặc định Youtue thường và số lượng chạy 10
```
python a_youtube.py
```
Thêm **-s** để xem video Short
Thêm **-p 15** chạy số lượng 15 link


## ✨ Tính năng nổi bật

* **📥 Thu thập nội dung tự động (WordPress Fetcher):**
Kết nối qua WordPress REST API (hoặc RSS) để quét, lọc và tải nội dung cùng hình ảnh từ các bài viết mới nhất.
* **🎙️ Chuyển văn bản thành giọng nói (Text-to-Speech):**
Tự động đọc nội dung bài viết và xuất ra file âm thanh chất lượng cao với giọng đọc tự nhiên.
* **🎬 Dựng video tự động (Auto Video Generator):**
Kết hợp giọng đọc, hình ảnh từ bài viết, nhạc nền và phụ đề (nếu có) để xuất ra video hoàn chỉnh chuẩn định dạng mạng xã hội.
* **📺 Tự động Upload YouTube:**
Sử dụng YouTube Data API v3 để tự động tải video lên kênh, điền sẵn tiêu đề, mô tả, thẻ tags và thiết lập chế độ hiển thị.
* **📱 Tự động đăng bài Fanpage (Playwright Automation):**
Giả lập trình duyệt thực tế bằng **Playwright** để đăng nhập, tải video và đăng bài viết kèm liên kết lên Facebook Fanpage một cách mượt mà, hạn chế checkpoint.
* **🔄 Quản lý trạng thái & Lịch trình:**
Lưu lịch sử các bài viết đã xử lý (SQLite/JSON) để tránh trùng lặp và hỗ trợ chạy tự động theo lịch (Cronjob / Task Scheduler).

---

## 🛠️ Quy trình hoạt động (Workflow)

```text
[WordPress Website] 
       │ (1. Lấy bài viết & hình ảnh)
       ▼
[Text-to-Speech Engine] 
       │ (2. Tạo file âm thanh giọng đọc)
       ▼
[Video Renderer] 
       │ (3. Ghép ảnh + audio + sub => Video)
       ▼
  ┌────┴────┐
  ▼         ▼
[YouTube] [Facebook Fanpage]
(API v3)  (Playwright Browser)
```

Đổi tên file constants_ex.py thành constants.py và điểu chỉnh các tham số sau:

```
WP_API_URL = "https://domain.com/wp-json"
WP_USER = "Tên User website WP của bạn"
WP_APP_PASSWORD= "Mật khẩu App WP của bạn"
TELEGRAM_BOT_TOKEN=""
TELEGRAM_CHAT_ID=""
```
