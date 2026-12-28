from functions.ai_ollama import NonVietnameseOutputError, generate_story_type
from functions.rest_api import post_story_to_wp
from functions.utils import sanitize_title

MAX_RETRIES = 2
full_content = None

for attempt in range(1, MAX_RETRIES + 1):
    try:
        full_content = generate_story_type(raise_on_non_viet=True)
        break
    except NonVietnameseOutputError as e:
        print(f"[RETRY {attempt}/{MAX_RETRIES}] Hủy do ký tự lạ: {e}")

if full_content:
    parts = full_content.split('\n', 1)
    title = sanitize_title(parts[0]).strip()
    raw_content = parts[1].strip() if len(parts) > 1 else ''

    if title and raw_content:
        paragraphs = raw_content.split('\n')
        formatted_blocks = [
            (
                '<!-- wp:paragraph -->\n'
                f'<p class="wp-block-paragraph">{clean_p}</p>\n'
                '<!-- /wp:paragraph -->'
            )
            for p in paragraphs
            if (clean_p := p.strip())
        ]
        content = '\n'.join(formatted_blocks)

        post_story_to_wp(title=title, content=content, categories=[40])
        
    else:
        print("[SKIP] Thiếu tiêu đề hoặc nội dung, không đăng WordPress.")