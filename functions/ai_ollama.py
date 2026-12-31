import json
import ollama
import random
import re

from functions.utils import filter_story_text
from functions.database import get_random_topic

from constants import OLLAMA_SETUP, OLLAMA_MODEL

NON_VIET_PATTERN = re.compile(
    r'[\u4e00-\u9fff\u3400-\u4dbf\u3040-\u30ff\uac00-\ud7af]'
)

def classify_sentence_with_ollama(
        target_sentences: list[str] | str,
        prev_sentences: list[str] | None = None,
        next_sentences: list[str] | None = None,
    ):
    """
    Phân loại giọng đọc cho một hoặc nhiều câu bằng Ollama.
    Dùng tối đa 5 câu trước và 5 câu sau làm ngữ cảnh.
    Returns:
        [
            {
                "text": "Nguyên văn câu",
                "voice": 
                    "male" = "Nam
                    "female" = "Nữ"
                    "narrator" = "Người dẫn truyện",
                "emotion": 
                    "neutral" = "trung lập"
                    "excited" = "phấn khích"
                    "sad" = "buồn" 
                    "question" = "câu hỏi"
            }
        ]
    """

    # Cho phép truyền vào cả string lẻ hoặc list string
    if isinstance(target_sentences, str):
        targets = [target_sentences]
    else:
        targets = list(target_sentences)

    if not targets:
        return []

    # Rút gọn prompt, bổ sung từ điển nhân vật Bàn Long để giảm nhầm giới tính
    system_instruction ="""Bạn là bộ phân loại giọng đọc audio cho truyện.
Hãy dựa vào [NGỮ CẢNH 5 CÂU TRƯỚC] và [NGỮ CẢNH 5 CÂU SAU] để phân loại TỪNG CÂU trong phần [MỤC TIÊU CẦN PHÂN LOẠI].

KHÔNG phân loại các câu ở phần ngữ cảnh trước/sau.

Trả về ĐÚNG 1 JSON object có key "items" là một danh sách (list), số lượng phần tử BẰNG ĐÚNG số câu trong [MỤC TIÊU CẦN PHÂN LOẠI]:
{
  "items": [
    {"voice": "narrator|male|female", "emotion": "neutral|excited|sad|question"}
  ]
}

Quy tắc voice:
- "narrator": Lời dẫn truyện, miêu tả cảnh, hành động, suy nghĩ nội tâm không nằm trong dấu ngoặc kép thoại.
- "male": Lời thoại trực tiếp (trong ngoặc kép hoặc sau dấu hai chấm/gạch đầu dòng) của nhân vật nam.
- "female": Lời thoại trực tiếp của nhân vật nữ.

Quy tắc emotion:
- "question": Câu hỏi, nghi vấn, phân vân.
- "excited": Phấn khích, hô lớn, giận dữ, chiến đấu cao trào, kinh ngạc mạnh.
- "sad": Buồn bã, đau khổ, bi thương, thở dài thất vọng.
- "neutral": Kể chuyện bình thường, đối thoại điềm tĩnh."""

    # Lấy tối đa 5 câu trước và 5 câu sau
    prev_block = "\n".join(f"- {s}" for s in prev_sentences[-5:]) if prev_sentences else "Không có"
    next_block = "\n".join(f"- {s}" for s in next_sentences[:5]) if next_sentences else "Không có"
    target_block = "\n".join(f"{i+1}. {s}" for i, s in enumerate(targets))

    user_prompt = (
        f"[NGỮ CẢNH 5 CÂU TRƯỚC]:\n{prev_block}\n\n"
        f"[MỤC TIÊU CẦN PHÂN LOẠI ({len(targets)} câu)]:\n{target_block}\n\n"
        f"[NGỮ CẢNH 5 CÂU SAU]:\n{next_block}"
    )

    try:
        
        response = ollama.chat(
            model="qwen2.5:7b",
            format="json",
            messages=[
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt}
            ],
            options={
                "num_ctx": 4096,     # Tăng ngữ cảnh lên để chứa đủ 5 câu trước + 5 câu sau + mục tiêu
                "num_predict": 256,  # Tăng token đầu ra để không bị cắt JSON khi trả về list
                "repeat_penalty": 1.1,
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
        raw_items = parsed.get("items", [])

        valid_voices = {"male", "female", "narrator"}
        valid_emotions = {"neutral", "excited", "sad", "question"}

        results = []
        # Map kết quả theo đúng thứ tự câu gốc (đảm bảo không bị lệch hoặc mất chữ của text)
        for i, original_text in enumerate(targets):
            item = raw_items[i] if i < len(raw_items) and isinstance(raw_items[i], dict) else {}

            voice = item.get("voice", "narrator")
            if voice == "narrator":  # Phòng trường hợp model vẫn quen trả về tiếng Anh
                voice = "narrator"
            if voice not in valid_voices:
                voice = "narrator"

            emotion = item.get("emotion", "neutral")
            if emotion not in valid_emotions:
                emotion = "neutral"

            results.append({
                "text": original_text,
                "voice": voice,
                "emotion": emotion
            })

        return results

    except Exception as e:
        print(f"  ⚠️ Lỗi Ollama xử lý batch {len(targets)} câu -> Mặc định gán người dẫn truyện. (Lỗi: {e})")
        return [
            {
                "text": s,
                "voice": "narrator",
                "emotion": "neutral"
            }
            for s in targets
        ]

def generate_scene_prompts_sdxl_from_chapter(content: str) -> list[dict]:
    """
    Phân chia phân cảnh và tạo prompt SDX từ nội dung bằng Ollama.
    Args:
        content: str = Nội dung cần phân tích
    Returns:
        scenes: danh sách phân cảnh
            [
                {
                    scene_id:
                    scene_type:
                    sdxl_prompt: 
                }
            ]
    """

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
    scenes = generate_scene_prompts_sdxl_from_chapter(new_content)

    # Kiểm tra danh sách kết quả trả về
    if isinstance(scenes, list) and len(scenes) > 0:
        return random.choice(scenes)

    return None

def generate_story_type(category: str= "horror")-> str | None:
    """
        Sáng tác truyện ngắn theo thể loại {category}
    """

    topic = get_random_topic(category=category)

    system_prompt = """Bạn là một nhà văn chuyên viết truyện ngắn kinh dị, ma quái xuất sắc của Việt Nam.
        Quy tắc bắt buộc:
        1. Chỉ sử dụng 100% TIẾNG VIỆT tự nhiên, tuyệt đối không xuất hiện ký tự tiếng Trung, tiếng Anh hay ngôn ngữ khác trong toàn bộ văn bản.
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

    print(f"\nSystem_prompt: {system_prompt}")
    print(f"\nUser_prompt: {user_prompt}")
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
                print(f"\n[STOP] Phát hiện ký tự ngoài tiếng Việt: {token}")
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
    min_word: int = 200,
    max_word: int = 300
) -> str:
    """
    Tóm tắt nội dung chapter bằng Ollama khoảng {min_world} đến {max_world} từ
    tối ưu để tạo file wav bằng TTS làm YouTube Shorts (dưới 3 phút).
    """
    system_prompt = (
        f"Bạn là một biên kịch chuyên nghiệp chuyên viết kịch bản review/tóm tắt"
        f" truyện cho YouTube Shorts. Nhiệm vụ của bạn là tóm tắt lại nội dung"
        f" chương truyện được cung cấp thành một đoạn văn kể chuyện liền mạch,"
        f" cuốn hút.\n\nYÊU CẦU BẮT BUỘC:\n1. Độ dài: CHÍNH XÁC trong khoảng {min_word}"
        f" đến {max_word} từ TIẾNG VIỆT.\n2. Mở đầu bằng 1 câu hook gây tò mò hoặc kịch"
        f" tính ngay lập tức.\n3. Giữ lại các tình tiết chính, cao trào và kết"
        f" thúc mở để người nghe muốn xem tiếp.\n4. Văn phong tự nhiên như người"
        f" kể chuyện, dễ nghe khi chuyển sang giọng đọc (TTS).\n5. CHỈ trả về nội"
        f" dung tóm tắt bằng TIẾNG VIỆT thuần túy. Không viết lời mở đầu kiểu 'Dưới"
        f" đây là bản tóm tắt...', không dùng ký tự Markdown (như *, #, -), không"
        f" chèn tiếng Anh hay chữ Hán/Trung."
    )

    context_header = ""
    if story_name or chapter_name:
        context_header = f"Truyện: {story_name} | Chương: {chapter_name}\n"
        print(f"Bắt đầu dùng Ollama phân tích {context_header}")

    user_prompt = (
        f"{context_header}"
        f"Hãy tóm tắt nội dung chương truyện dưới đây trong khoảng {min_word}-{max_word} từ:\n\n"
        f"{content}"
    )

    stream = ollama.chat(
        model=OLLAMA_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        options={
            "temperature": 0.25,
            "top_p": 0.9,
            "repeat_penalty": 1.15,
            "num_ctx": 16384,
            "num_predict": int(max_word * 2.0),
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
                print(f"\n[STOP] Phát hiện ký tự ngoài tiếng Việt: {token}")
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

def goi_y_nguyen_lieu(chu_de="bữa tối gia đình Việt"):
    schema = {
        "type": "object",
        "properties": {
            "nguyen_lieu": {
                "type": "array",
                "items": {"type": "string"}
            }
        },
        "required": ["nguyen_lieu"]
    }

    response = ollama.chat(
        model='qwen2.5:14b',
        messages=[
            {'role': 'system', 'content': 'Bạn là đầu bếp Việt Nam. Chỉ liệt kê nguyên liệu thô, ngắn gọn.'},
            {'role': 'user', 'content': f'Gợi ý 4 đến 6 nguyên liệu chính để nấu một {chu_de}.'}
        ],
        format=schema,
        options={'temperature': 0.9}  # Tăng temperature để mỗi lần gọi ra nguyên liệu đa dạng hơn
    )

    data = json.loads(response['message']['content'])
    return ", ".join(data['nguyen_lieu'])

def tao_cong_thuc(nguyen_lieu, thoi_gian="30 phút"):
    prompt = f"""
    Hãy đóng vai một đầu bếp chuyên nghiệp. 

    Từ các nguyên liệu sau: {nguyen_lieu}
    Hãy gợi ý 1 món ăn ngon có thể nấu trong khoảng {thoi_gian}.
    
    Trình bày rõ ràng gồm:
    1. Tên món ăn
    2. Thời gian nấu
    3. Nguyên liệu cần chuẩn bị (kèm định lượng)
    4. Các bước thực hiện chi tiết
    5. Mẹo nhỏ để món ăn ngon hơn
    6. sdxl_prompt: Viết 1 đoạn mô tả món ăn bằng tiếng Anh (khoảng 25-40 từ) dùng để tạo ảnh bằng Stable Diffusion XL, phong cách chụp ảnh ẩm thực chuyên nghiệp (food photography, natural lighting, appetizing, plated nicely on ceramic dish, top-down or 45-degree angle, shallow depth of field, high detail).
    """

    schema = {
        "type": "object",
        "properties": {
            "ten_mon": {"type": "string"},
            "thoi_gian_nau": {"type": "string"},
            "nguyen_lieu": {
                "type": "array",
                "items": {"type": "string"}
            },
            "cac_buoc": {
                "type": "array",
                "items": {"type": "string"}
            },
            "trinh_bay": {
                "type": "array",
                "items": {"type": "string"}
            },
            "sdxl_prompt": {"type": "string"}
        },
        "required": ["ten_mon", "thoi_gian_nau", "nguyen_lieu", "cac_buoc", "sdxl_prompt"]
    }

    stream = ollama.chat(
        model='qwen2.5:14b',
        messages=[
            {'role': 'system', 'content': 'Bạn là một đầu bếp Việt Nam thân thiện, sáng tạo.'},
            {'role': 'user', 'content': prompt}
        ],
        format=schema,
        stream=True,
        keep_alive=0
    )
    
    chunks = []
    count_token = 0
    eval_count = 0

    try:
        for chunk in stream:
            msg = chunk.get('message') or {}
            token = msg.get('content') or ''

            if NON_VIET_PATTERN.search(token):
                print(f"\n[STOP] Phát hiện ký tự ngoài tiếng Việt: {token}")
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