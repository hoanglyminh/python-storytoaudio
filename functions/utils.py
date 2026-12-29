import html
import json
import os
import re
from urllib.parse import parse_qs, urlparse
from bs4 import BeautifulSoup

def html_to_text(raw_content: str) -> str:
    """
    Chuyển đổi nội dung HTML sang văn bản thuần, giữ ngắt dòng và giải mã entities.
    param raw_content: Nội dung HTML cần chuyển đổi.
    return: Văn bản thuần đã được xử lý.
    """
    if not raw_content:
        return ""

    soup = BeautifulSoup(raw_content, "html.parser")

    # Bỏ các thẻ không phải nội dung đọc
    for tag in soup(["script", "style"]):
        tag.decompose()

    # Chuyển <br> thành xuống dòng để giữ mạch tách dòng
    for br in soup.find_all("br"):
        br.replace_with("\n")

    blocks = soup.find_all(["p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre"])
    if blocks:
        lines: list[str] = []
        for block in blocks:
            text = html.unescape(block.get_text(" ", strip=True))
            text = re.sub(r"[ \t]+", " ", text).strip()
            if text:
                lines.append(text)
        return "\n".join(lines)

    # Fallback nếu HTML không có thẻ block
    plain = html.unescape(soup.get_text("\n"))
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in plain.splitlines()]
    return "\n".join(line for line in lines if line)

def filter_story_text(text: str, max_words: int | None = 800) -> str:
    if not text:
        return ""

    # 1. Xóa các ký tự ngoặc kép / ngoặc cong / ngoặc guillemet (giữ nguyên chữ bên trong)
    text = re.sub(r'["“”«»‘’]+', '', text)

    # 2. Xóa dấu nháy đơn ' nhưng vẫn giữ nếu nằm giữa từ (ví dụ: don't)
    text = re.sub(r"(?<!\w)'+|'+(?!\w)", '', text)

    # 3. Chuẩn hóa khoảng trắng và cắt theo max_words (nếu có truyền)
    words = text.split()
    if max_words is not None:
        words = words[:max_words]
    return ' '.join(words)

def sanitize_title(raw_title: str) -> str:
    raw_title = raw_title.strip()
    clean_title = re.sub(
        r'^tiêu\s*đề(?:\s*truyện)?\s*:\s*',
        '',
        raw_title,
        flags=re.IGNORECASE
    ).strip()
    return clean_title

def sanitize_filename(filename: str) -> str:
    """
    Làm sạch tên file để tránh lỗi hệ thống tập tin.
    Args:
        filename: Tên file cần làm sạch.
    Returns:
        str: Tên file đã được làm sạch.
    """
    cleaned = re.sub(r'[\\/*?:"\'<>|]', "", filename)
    result = " ".join(cleaned.split()).strip()
    return result or "output"

def clean_content(raw_content: str | None) -> str:
    
    if not raw_content:
        return ""

    text = str(raw_content)

    # 1. Loại bỏ block script/style trước để không lọt code vào lời đọc
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)

    # 2. Chuyển <br>, </p>, </div>, <li>... thành xuống dòng/dấu ngắt để giữ nhịp câu
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</(p|div|li|h[1-6]|blockquote)>", "\n", text, flags=re.I)

    # 3. Xóa toàn bộ thẻ HTML còn lại
    text = re.sub(r"<[^>]+>", "", text)

    # 4. Giải mã HTML entities (&quot;, &#39;, &amp;, &nbsp;...)
    text = html.unescape(text)
    text = text.replace("\u00a0", " ")

    # 5. Xóa dấu ngoặc kép / dấu ngoặc đơn dư thừa ("", '', “”, ‘’)
    # Lưu ý: giữ dấu nháy đơn nếu nằm giữa chữ cái (VD: don't), xóa nếu bao quanh từ/câu
    text = re.sub(r'["“”]+', "", text)
    text = re.sub(r"(?<!\w)'+|'+(?!\w)", "", text)

    # 6. Chuẩn hóa khoảng trắng và dòng trống cho TTS + phụ đề
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)

    return text.strip()

def split_content(content: str, chunk_size: int = 5) -> list[str]:
    """
    Chia văn bản {content} thành các đoạn nhỏ dựa trên số lượng {chunk_size} dòng.
    Trả về danh sách các đoạn văn bản.
    Param: 
        content: Văn bản cần chia.
        chunk_size: Số lượng dòng trong mỗi đoạn.
    Returns: 
        list: Danh sách các đoạn văn bản.
    """
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    return [
        "\n".join(lines[i : i + chunk_size])
        for i in range(0, len(lines), chunk_size)
    ]

def remove_temp_file(file_path):
    """
    Xóa file tạm nếu tồn tại.
    """
    if not file_path:
        return
    if file_path and os.path.exists(file_path):
        try:
            os.remove(file_path)
            print(f"🗑️ Đã xóa file tạm: {file_path}")
        except Exception as e:
            print(f"⚠️ Không thể xóa file {file_path}: {e}")

def save_scenes_to_json(
    scenes_data: list, filename: str, output_dir: str = "outputs"
) -> str:
    """Lưu danh sách phân cảnh ra file JSON để lưu trữ dữ liệu."""
    os.makedirs(output_dir, exist_ok=True)
    safe_title = (
        "".join([c if c.isalnum() else "_" for c in filename])
        .strip("_")
        .lower()
    )
    filepath = os.path.join(output_dir, f"{safe_title}_scenes.json")

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(scenes_data, f, ensure_ascii=False, indent=4)

    print(f"💾 Đã lưu file JSON phân cảnh tại: {filepath}")
    return filepath

def extract_playlist_id(url_or_id):
    """
    Trích xuất ID chuẩn từ URL hoặc giữ nguyên nếu đã là ID.
    """
    if "youtube.com" in url_or_id or "youtu.be" in url_or_id:
        parsed_url = urlparse(url_or_id)
        query_params = parse_qs(parsed_url.query)
        return query_params.get("list", [url_or_id])[0]
    return url_or_id

def replace_chapter_in_url(url, new_id):
    """
        Thay thế số chương (chapter_id) cũ bằng số chương (chapter_id) mới
        Returns:
           str: URL mới với số chương mới
    """
    match = re.search(r'chapter-(\d+)\.json', url)
    if match:
        old_num_str = match.group(1)
        return url.replace(f"chapter-{old_num_str}.json", f"chapter-{new_id}.json")
    return url