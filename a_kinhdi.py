import re

from functions.ai_ollama import generate_story_type
from functions.rest_api import post_story_to_wp
from functions.utils import sanitize_title

full_content = generate_story_type()

if full_content:
    # Tách chuỗi thành 2 phần: phần đầu tiên là dòng 1 (title), phần còn lại là nội dung (content)
    parts = full_content.split('\n', 1)
    # Xừ lý title
    title = sanitize_title(parts[0])
    # Xừ lý content
    raw_content = parts[1].strip() if len(parts) > 1 else ''
    paragraphs = raw_content.split('\n')
    formatted_blocks = []
    for p in paragraphs:
        clean_p = p.strip()
        if clean_p:
            gutenberg_block = (
                '<!-- wp:paragraph -->\n'
                f'<p class="wp-block-paragraph">{clean_p}</p>\n'
                '<!-- /wp:paragraph -->'
            )
            formatted_blocks.append(gutenberg_block)
    content = '\n'.join(formatted_blocks)

    # Post bài viết lên Wordpress
    post_story_to_wp(title=title.title(), content=content, categories=[40])
    