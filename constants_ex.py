FOLDER_DATA = "./dataset"
DB_PATH = "./dataset/database.db"
IMAGES_DIR = "./dataset/images"
VIDEOS_DIR="./dataset/videos"
AUDIO_DIR="./dataset/audios"
JSON_DIR="./dataset/jsons"
ZEROTTS_MODEL_DIR="./models/zerotts"
LOCAL_MODEL_IMAGE_PATH = "./models/playground-v2.5"
DEFAULT_VOICE = "huuduc"
DEFAULT_LIST_VOICE = ["baotrang", "giahuy", "hamy", "huuduc", "kimoanh", "maichi", "quangminh", "tiendat"]
DEFAULT_HEIGHT=768
DEFAULT_WIDTH=1344
WP_API_URL = "https://domain.com/wp-json"
WP_USER=""
WP_APP_PASSWORD=""
SCOPES_YOUTUBE = ["https://www.googleapis.com/auth/youtube.force-ssl"]
TELEGRAM_BOT_TOKEN = ""
TELEGRAM_CHAT_ID = ""
FB_PAGE_ASSET_ID=None
OLLAMA_MODEL='qwen2.5:14b'
OLLAMA_SETUP = {
    'model': 'qwen2.5:14b', # qwen2.5:14b | qwen3:14b
    'format': 'json',
    'options':{
        "num_ctx": 24576,  # Mở rộng window context để nạp trọn chương truyện : tối đa 32768
        "num_predict": 4096,
        "temperature": 0.0,  # Giảm độ tự do để đảm bảo trả về đúng cấu trúc JSON
        "top_p": 0.8, # Khuyên dùng cho dòng Qwen để phản hồi ổn định hơn
    },
}
TEXT_INTRO = "Chào mừng bạn đến với KÊNH đọc truyện. Cảm ơn bạn đã lựa chọn không gian này để dừng chân sau những giờ làm việc mệt mỏi..."
TEXT_AD = "Bạn đang nghe truyện tại Website Xem truyện mới chấm cơm. "
TEXT_OUTTRO = "Diễn biến tiếp theo sẽ ra sao? Hãy bấm Đăng ký và Theo dõi kênh ngay để đón xem chương tiếp theo sớm nhất nhé! "
DURATION_IMAGE = 7
