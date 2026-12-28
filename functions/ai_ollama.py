import json
import ollama
import random
import re

from functions.utils import filter_story_text
from functions.database import get_random_topic

from constants import OLLAMA_SETUP, OLLAMA_MODEL

class NonVietnameseOutputError(RuntimeError):
    """Ném ra khi stream sinh ký tự ngoài tiếng Việt."""

def classify_sentence_with_ollama(chapter_text: str, prev_sentences: list[str] | None = None):
    """
    Đánh giá một câu văn đầu vào bằng Ollama (tối ưu cho truyện Bàn Long).
    Returns:
        {
            "speaker": "narrator" | "male" | "female",
            "emotion": "neutral" | "excited" | "sad" | "question",
            "text": "Nguyên văn câu đầu vào"
        }
    """
    # Rút gọn prompt, bổ sung từ điển nhân vật Bàn Long để giảm nhầm giới tính
    system_instruction = """Bạn là bộ phân loại giọng đọc audio cho truyện.
Chỉ phân loại câu [MỤC TIÊU] (dựa thêm vào [NGỮ CẢNH TRƯỚC] nếu có để đoán đúng người nói).
Trả về ĐÚNG 1 JSON object gồm 2 trường:
{"speaker": "narrator|male|female", "emotion": "neutral|excited|sad|question"}

Quy tắc speaker:
- "narrator": Lời dẫn truyện, miêu tả cảnh, hành động, suy nghĩ nội tâm không nằm trong dấu ngoặc kép thoại.
- "male": Lời thoại trực tiếp (thường trong ngoặc kép hoặc sau dấu hai chấm/gạch đầu dòng) của nhân vật nam (Lâm Lôi, Bối Bối, Hoắc Cách, Đức Tư Nhĩ, Bối Lỗ Đặc, Oa Đốn, Gia Lợi, Tát Đức Lặc...).
- "female": Lời thoại trực tiếp của nhân vật nữ (Đề Lệ Á, Ni Ni, A Lệ Tư, Bối Kỳ, Địch Khắc Tây...).

Quy tắc emotion:
- "question": Câu hỏi, nghi vấn, phân vân.
- "excited": Phấn khích, hô lớn, giận dữ, chiến đấu cao trào, kinh ngạc mạnh.
- "sad": Buồn bã, đau khổ, bi thương, thở dài thất vọng.
- "neutral": Kể chuyện bình thường, đối thoại điềm tĩnh.

Ví dụ:
[NGỮ CẢNH TRƯỚC]: Đề Lệ Á khẽ cắn môi, ánh mắt đầy lo lắng nhìn Lâm Lôi.
[MỤC TIÊU]: "Huynh thật sự muốn tiến vào Ma Thú sơn mạch sao?"
-> {"speaker": "female", "emotion": "question"}

[NGỮ CẢNH TRƯỚC]: Không có
[MỤC TIÊU]: Dưới ánh trăng lạnh lẽo, Hắc Long gầm lên một tiếng vang động cả thung lũng.
-> {"speaker": "narrator", "emotion": "excited"}"""

    context_block = "Không có"
    if prev_sentences:
        context_block = " ".join(prev_sentences[-2:]).strip()

    user_prompt = f"[NGỮ CẢNH TRƯỚC]: {context_block}\n[MỤC TIÊU]: {chapter_text}"

    try:
        response = ollama.chat(
            model=OLLAMA_MODEL,
            format="json",
            messages=[
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt}
            ],
            options={
                "num_ctx": 2048,
                "num_predict": 64,
                "repeat_penalty": 1.15,
                "temperature": 0.0,
                "top_p": 0.8,
            }
        )

        raw_content = response["message"]["content"].strip()
        if raw_content.startswith("```"):
            raw_content = raw_content.split("```")[1]
            if raw_content.startswith("json"):
                raw_content = raw_content[4:]
            raw_content = raw_content.strip()

        parsed = json.loads(raw_content)

        # Kiểm tra giá trị hợp lệ (validate) tránh model trả về nhãn lạ
        speaker = parsed.get("speaker", "narrator")
        if speaker not in {"narrator", "male", "female"}:
            speaker = "narrator"

        emotion = parsed.get("emotion", "neutral")
        if emotion not in {"neutral", "excited", "sad", "question"}:
            emotion = "neutral"

        return {
            "speaker": speaker,
            "emotion": emotion,
            "text": chapter_text
        }

    except Exception as e:
        print(f"  ⚠️ Lỗi Ollama xử lý câu: '{chapter_text[:20]}...' -> Mặc định gán Narrator. (Lỗi: {e})")
        return {
            "speaker": "narrator",
            "emotion": "neutral",
            "text": chapter_text
        }

def generate_scene_prompts_from_chapter(content: str) -> list[dict]:
    """Gửi toàn bộ nội dung chương sang Ollama để chia phân cảnh và tạo prompt SDXL."""

    system_instruction = (
        "You are an expert AI prompt engineer for Stable Diffusion XL focusing EXCLUSIVELY on epic environments and scenery. "
        "Analyze the full chapter content, extract the core majestic atmosphere or setting, and generate a pure landscape SDXL prompt.\n\n"
        "Return a JSON object with a single key 'scenes' containing an array of scene objects. "
        "Do NOT wrap in markdown code blocks.\n"
        "Each object in the 'scenes' array must have:\n"
        "- 'scene_id': integer (starting from 1)\n"
        "- 'scene_type': string (MUST be one of these exact categories: 'river', 'sky', 'mountain', 'architecture', 'forest')\n"
        "- 'sdxl_prompt': detailed SDXL prompt in English for this specific landscape/environment ONLY (STRICTLY NO HUMANS OR CHARACTERS)\n\n"
        "RULES FOR 'sdxl_prompt':\n"
        "ALWAYS append these exact quality and landscape style tags to the end of every 'sdxl_prompt':\n"
        "', no humans, solo environment, landscape focus, masterpiece poster design, 3D Xianxia donghua environment style, "
        "Record of a Mortal's Journey to Immortality art style, floating immortal mountains, ancient misty taoist shrines, "
        "glowing spiritual energy, swirling mystic clouds, god rays, volumetric lighting, cinematic composition, "
        "epic elemental magic effects, Unreal Engine 5 render, Octane Render, 8k resolution, hyperdetailed scenery'"
    )

    response = ollama.chat(
        **OLLAMA_SETUP,
        messages=[
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": f"Full chapter content:\n{content}"},
        ],
    )

    raw_content = response["message"]["content"].strip()

    try:

        data = json.loads(raw_content)

        # Trích xuất dữ liệu danh sách scenes an toàn
        if isinstance(data, dict):
            if "scenes" in data and isinstance(data["scenes"], list):
                return data["scenes"]
            for val in data.values():
                if isinstance(val, list):
                    return val
        elif isinstance(data, list):
            return data

        return []

    except json.JSONDecodeError:
        print("❌ Lỗi parse JSON từ Ollama. Nội dung thô:")
        print(raw_content)
        return []

def generate_prompts_image(content: str) -> list | None:
    """
    Gọi hàm chia phân cảnh chương truyện và trả về 'sdxl_prompt' của cảnh đầu tiên.
    Args:
        content (str): Nội dung chương truyện.
    Returns:
        str: trả về ngẫu nhiên prompt SDXL trong danh sách của generate_scene_prompts_from_chapter()
    """
    if not content or not content.strip():
        return None

    new_content = filter_story_text(content, max_words=2000)

    # Gọi hàm chia phân cảnh chương truyện
    scenes = generate_scene_prompts_from_chapter(new_content)

    # Kiểm tra danh sách kết quả trả về
    if isinstance(scenes, list) and len(scenes) > 0:
        return random.choice(scenes)

    return None

def generate_story_type(raise_on_non_viet: bool = True)-> str | None:

    NON_VIET_PATTERN = re.compile(
        r'[\u4e00-\u9fff\u3400-\u4dbf\u3040-\u30ff\uac00-\ud7af]'
    )

    topic = get_random_topic()

    system_prompt = """Bạn là một nhà văn chuyên viết truyện ngắn kinh dị, ma quái xuất sắc của Việt Nam.
        Quy tắc bắt buộc:
        1. Chỉ sử dụng 100% tiếng Việt tự nhiên, tuyệt đối không xuất hiện ký tự tiếng Trung, tiếng Anh hay ngôn ngữ khác trong toàn bộ văn bản.
        2. Giữ logic nhân vật, bối cảnh và mối quan hệ gia đình nhất quán từ đầu đến cuối truyện.
        3. Xây dựng bối cảnh Việt Nam chân thực, gần gũi nhưng u ám.
        4. Đặt tiêu đề truyện ấn tượng ở dòng đầu tiên (viết hoa toàn bộ).
        5. Triển khai mạch truyện có nhịp độ rõ ràng: mở đầu gợi tò mò -> căng thẳng leo thang qua từng sự kiện -> cao trào, cú twist lạnh gáy và kết thúc dứt khoát.
        6. Không lặp lại cùng một hành động, âm thanh hay mô tả qua nhiều đoạn liên tiếp.
        7. Không viết lời mở đầu hay bình luận ngoài lề, đi thẳng vào tiêu đề và nội dung truyện.
    """

    user_prompt = (
        f'Hãy sáng tạo một truyện ngắn kinh dị hoàn chỉnh (dài khoảng 1200 đến 1600 từ) '
        f'lấy cảm hứng từ chi tiết: "{topic}".\n'
        'Yêu cầu cấu trúc liền mạch (không chia đề mục): '
        '1/3 đầu thiết lập bối cảnh và dấu hiệu bất thường đầu tiên; '
        '1/3 giữa nhân vật điều tra hoặc đối mặt trực tiếp khiến nguy hiểm leo thang; '
        '1/3 cuối bùng nổ cao trào, lật mở cú twist bất ngờ và kết thúc dứt khoát ngay tại đó.'
    )

    print(f"\n{user_prompt}")
    print("\nĐang suy nghĩ...\n")

    stream = ollama.chat(
        model=OLLAMA_MODEL,
        messages=[
            { 'role': 'system', 'content': system_prompt },
            { 'role': 'user', 'content': user_prompt },
        ],
        options={
            'num_ctx': 8192,
            'num_predict': 3500,
            'repeat_last_n': 256,
            'repeat_penalty': 1.12, # câu văn đa dạng
            'temperature': 0.8,  # Tăng độ sáng tạo, phong phú từ ngữ
            'top_p': 0.85,
        },
        stream=True
    )
    
    chunks = []
    count_token = 0
    eval_count = 0

    try:
        for chunk in stream:
            msg = chunk.get('message') or {}
            token = msg.get('content') or ''

            if NON_VIET_PATTERN.search(token):
                print(f"\n[STOP] Phát hiện ký tự ngoài tiếng Việt: {token!r}")
                if raise_on_non_viet:
                    raise NonVietnameseOutputError(f"Ký tự lạ: {token!r}")
                return None

            print(token, end='', flush=True)
            chunks.append(token)
            count_token += 1

            if chunk.get('done'):
                eval_count = chunk.get('eval_count', count_token)
                print()
    finally:
        close_fn = getattr(stream, 'close', None)
        if callable(close_fn):
            try:
                close_fn()
            except Exception:
                pass

    full_content = ''.join(chunks)
    print(
        f"\nSố chunk nhận được: {count_token} | "
        f"Số token output (Ollama): {eval_count} | "
        f"Stopped: False"
    )
    return full_content

def parse_scene_to_actions(text: str) -> list[dict]:
    """
    Phân tích cảnh truyện và trích xuất các hành động, âm thanh, hiệu ứng.
    Args:
        text (str): Nội dung cảnh truyện.
    Returns:
        list[dict]: Danh sách các hành động, âm thanh, hiệu ứng.
    """
    SYSTEM_PROMPT = """Bạn là bộ phân tích kịch bản âm thanh cho truyện kinh dị.
    Trả về duy nhất một JSON object có khóa "steps" là mảng các object:
    - {"action": "read", "content": "<giữ nguyên văn đoạn gốc>", "note": "<ghi chú giọng đọc>"}
    - {"action": "import", "content": "<tên file trong danh sách>", "note": "<cách chèn âm thanh>"}

    Danh sách file cho phép:
    soft_wind.mp3, wind_howl.mp3, scream_gasps_a.mp3,
    window_open_creak.mp3, morning_birds_distant.mp3,
    thunder_distant.mp3, thunder_crack.mp3,
    heavy_cloth_rustle.mp3, ghost_whisper.mp3

    Không sửa chữ trong các block "read". Không xuất văn bản ngoài JSON."""
    
    payload = {
        "model": OLLAMA_SETUP['model'],
        "format": "json",
        "stream": False,
        "options": {
            "temperature": 0.15,
            "num_ctx": 8192
        },
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text}
        ]
    }

    try:
        response = ollama.chat(**payload)
        raw_content = response['message']['content'].strip()
        if raw_content.startswith("```"):
            raw_content = raw_content.split("```")[1]
            if raw_content.startswith("json"):
                raw_content = raw_content[4:]
        raw_content = raw_content.strip()

        data = json.loads(raw_content)
        if isinstance(data, dict) and "steps" in data and isinstance(data["steps"], list):
            return data["steps"]
        else:
            print("❌ JSON không có khóa 'steps' hợp lệ. Nội dung thô:")
            print(raw_content)
            return []
    except Exception as e:
        print(f"❌ Lỗi Ollama khi phân tích cảnh: {e}")
        return []
    
def summarize_chapter_for_shorts(
    content: str,
    story_name: str = "",
    chapter_name: str = "",
) -> str:
    """Tóm tắt nội dung chapter bằng Ollama (qwen2.5:14b) khoảng 350-400 từ

    tối ưu để đọc TTS làm YouTube Shorts (dưới 3 phút).
    """
    system_prompt = (
        "Bạn là một biên kịch chuyên nghiệp chuyên viết kịch bản review/tóm tắt"
        " truyện cho YouTube Shorts. Nhiệm vụ của bạn là tóm tắt lại nội dung"
        " chương truyện được cung cấp thành một đoạn văn kể chuyện liền mạch,"
        " cuốn hút.\n\nYÊU CẦU BẮT BUỘC:\n1. Độ dài: CHÍNH XÁC trong khoảng 250"
        " đến 350 từ tiếng Việt.\n2. Mở đầu bằng 1 câu hook gây tò mò hoặc kịch"
        " tính ngay lập tức.\n3. Giữ lại các tình tiết chính, cao trào và kết"
        " thúc mở để người nghe muốn xem tiếp.\n4. Văn phong tự nhiên như người"
        " kể chuyện, dễ nghe khi chuyển sang giọng đọc (TTS).\n5. CHỈ trả về nội"
        " dung tóm tắt bằng tiếng Việt thuần túy. Không viết lời mở đầu kiểu 'Dưới"
        " đây là bản tóm tắt...', không dùng ký tự Markdown (như *, #, -), không"
        " chèn tiếng Anh hay chữ Hán/Trung."
    )

    context_header = ""
    if story_name or chapter_name:
        context_header = f"Truyện: {story_name} | Chương: {chapter_name}\n\n"
        print(f"Bắt đầu dùng Ollama phân tích {context_header}")

    user_prompt = (
        f"{context_header}"
        "Hãy tóm tắt nội dung chương truyện dưới đây trong khoảng 250-350 từ:\n\n"
        f"{content}"
    )

    payload = {
        "model": OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": True,
        "options": {
            "temperature": (
                0.2
            ),  # Thấp để AI bám sát nội dung gốc, hạn chế bịa tình tiết
            "top_p": 0.9,
            "num_ctx": 16384,  # Đủ rộng để chứa trọn 1 chapter truyện dài
        },
    }

    try:
        stream = ollama.chat(**payload)
        full_content = ''
        count_token = 0
        eval_count = 0
        for chunk in stream:
            token = chunk['message']['content']
            print(token, end='', flush=True)
            full_content += token  # Cộng dồn lại để return
            count_token += 1
            if chunk.get('done'):
                eval_count = chunk.get('eval_count', count_token)
                print()
        print(f"\nSố chunk nhận được: {count_token} | Số token output (Ollama): {eval_count}")
        return full_content
    except Exception as e:
        print(f"❌ Lỗi Ollama khi phân tích cảnh: {e}")
        return []
