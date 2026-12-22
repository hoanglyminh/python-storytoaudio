import os
import sqlite3
from datetime import datetime
from typing import Callable, Iterable, Optional

from constants import DB_PATH
from functions.utils import replace_chapter_in_url

def init_db():
    """
    Khởi tạo cơ sở dữ liệu SQLite và tự động tạo bảng scenes nếu chưa tồn tại.
    """
    # Tạo thư mục chứa database nếu chưa tồn tại
    db_dir = os.path.dirname(DB_PATH)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        # Tạo bảng scenes với các trường phù hợp
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS scenes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scene_type TEXT,
                image_path TEXT,
                story_id INTEGER DEFAULT 0,
                chapter_id INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Tạo index cho scene_type (như bạn đã có)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_scene_type ON scenes (scene_type)
        """)
        
        # Tạo composite index kết hợp story_id và chapter_id
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_story_chapter ON scenes (story_id, chapter_id)
        """)
        
        conn.commit()
        conn.close()
        print(f"✅ Khởi tạo database và bảng 'scenes' thành công tại: {DB_PATH}")
    except Exception as e:
        print(f"❌ Lỗi khi khởi tạo database: {e}")

def connect_db():
    """
    Kết nối đến SQLite Database.
    """

    if not os.path.exists(DB_PATH):
        print(f"⚠️ Không tìm thấy database tại {DB_PATH}. Đang tiến hành khởi tạo mới...")
        init_db()

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    return conn, cursor

def check_column_exists(table: str = "scenes", column_name: str = "") -> bool:
    """
    Kiểm tra xem một cột có tồn tại trong bảng SQLite hay không.
    Trả về True nếu tồn tại, False nếu không.
    """
    if not table or not column_name:
        return False

    conn, cursor = connect_db()
    try:
        cursor.execute(f"PRAGMA table_info(`{table}`)")
        columns = [row[1] for row in cursor.fetchall()]
        return column_name in columns
    except Exception as e:
        print(f"Lỗi khi kiểm tra cột trong bảng {table}: {e}")
        return False
    finally:
        conn.close()

def _build_where_clause(
    args_where: Optional[Iterable[str]],
    table: Optional[str] = None,
    column_exists_fn: Optional[Callable[[str, str], bool]] = None,
    condition_formatter: Optional[Callable[[str], str]] = None,
) -> str:
    """Dựng chuỗi mệnh đề WHERE từ danh sách điều kiện SQL."""
    query_where = " WHERE 1 = 1"
    if not args_where:
        return query_where

    processed_conditions: list[str] = []

    for cond in args_where:
        if not cond:
            continue
        cond_str = cond.strip()
        if not cond_str:
            continue

        if table and column_exists_fn:
            col_check = (
                cond_str.split("!=")[0]
                .split("=")[0]
                .split(" LIKE ")[0]
                .split(">")[0]
                .split("<")[0]
                .strip()
            )
            if " " not in col_check and not column_exists_fn(table, col_check):
                print(f"Cảnh báo: Cột '{col_check}' không tồn tại trong bảng '{table}'!")

        if condition_formatter:
            formatted_cond = condition_formatter(cond_str)
        elif " OR " in cond_str.upper() and not (
            cond_str.startswith("(") and cond_str.endswith(")")
        ):
            formatted_cond = f"({cond_str})"
        else:
            formatted_cond = cond_str

        processed_conditions.append(formatted_cond)

    if processed_conditions:
        conditions_query = " AND ".join(processed_conditions)
        query_where += f" AND {conditions_query}"

    return query_where

def insert_db(table: str = 'scenes', data: dict | list[dict] = None) -> bool:
  """
    Chèn 1 hoặc nhiều bản ghi vào bảng SQLite.
    Ví dụ 1 bản ghi:
      insert_db("story_topics", {"topic": "11", "category": "horror"})
    Ví dụ nhiều bản ghi:
      insert_db("story_topics", [{"topic": "...", "category": "..."}, {"topic": "...", "category": "..."}])
  """
  if not data:
    return False

  # Chuẩn hóa về dạng list[dict] để xử lý thống nhất
  rows = [data] if isinstance(data, dict) else list(data)
  if not rows or not all(isinstance(row, dict) and row for row in rows):
    return False

  # Lấy danh sách cột từ bản ghi đầu tiên
  columns = list(rows[0].keys())
  col_sql = ', '.join(f'`{col}`' for col in columns)
  placeholders = ', '.join('?' for _ in columns)

  # Chuyển từng dict thành tuple theo đúng thứ tự columns
  values_list = [tuple(row.get(col) for col in columns) for row in rows]

  conn, cursor = connect_db()
  try:
    sql = f'INSERT OR IGNORE INTO `{table}` ({col_sql}) VALUES ({placeholders})'
    if len(values_list) == 1:
      cursor.execute(sql, values_list[0])
    else:
      cursor.executemany(sql, values_list)
    conn.commit()
    return cursor.rowcount > 0
  except Exception as e:
    print(f'Lỗi insert vào bảng {table}: {e}')
    if conn:
      conn.rollback()
    return False
  finally:
    if conn:
      conn.close()

def save_scene_to_db(
        image_path: str,
        scene_type: str,
        story_id: int = 0,
        chapter_id: int = 0
) -> str | None:
    """
    Nhân bản ảnh vào dataset/images với tên định dạng: [scene_type]_[story_id]_[chapter_id].[ext] 
    và lưu thông tin vào SQLite.
    """
    try:
        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # Lưu vào SQLite Database
        conn, cursor = connect_db()
        cursor.execute("""
            INSERT INTO scenes (scene_type, image_path, story_id, chapter_id, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (scene_type, image_path, story_id, chapter_id, created_at))
        conn.commit()
        conn.close() 
        print(f"✅ Đã lưu thông tin ảnh vào DB thành công: {image_path}")
        return image_path

    except Exception as e:
        print(f"❌ Lỗi khi copy file hoặc lưu DB: {e}")
        return None

def get_random_topic(category: str = "horror") -> str | None:
    """
    Lấy ngẫu nhiên topic từ database theo category.
    """
    conn, cursor = connect_db()
    try:
        conditions = ["category = ?"]
        params: list = [category]

        where_sql = " WHERE " + " AND ".join(conditions)
        sql = (
            f"SELECT topic FROM story_topics {where_sql} ORDER BY RANDOM() LIMIT 1"
        )

        # Truyền params làm tham số thứ 2 cho execute()
        cursor.execute(sql, params)
        row = cursor.fetchone()
        return row[0] if row else None
    finally:
        conn.close()

def get_random_images_from_db(
  table:str = "scenes",
  limit: int = 10,
  args_where: Optional[Iterable[str]] = None,
  column_exists_fn: Optional[Callable[[str, str], bool]] = None,
  condition_formatter: Optional[Callable[[str], str]] = None,
) -> list[str]:
    """
    Lấy danh sách đường dẫn ảnh ngẫu nhiên từ database.
    ex: 
        arg_where=["story_id != '' OR chapter_id != ''", "scene_type = 'sky'"]
        query where: WHERE 1 = 1 AND (story_id != '' OR chapter_id != '') AND scene_type = 'sky'
    """

    query_where = _build_where_clause(
        args_where=args_where,
        table=table,
        column_exists_fn=column_exists_fn,
        condition_formatter=condition_formatter,
    )

    sql = f"SELECT image_path FROM {table}{query_where} ORDER BY RANDOM() LIMIT ?"

    conn, cursor = connect_db()
    try:
        cursor.execute(sql, (limit,))
        rows = cursor.fetchall()
    finally:
        conn.close()

    return [row[0] for row in rows]

def get_next_chapter_info(story_id:int, current_chapter_json_url:str) -> str | None:
    conn, cursor = connect_db()
    cursor.execute("SELECT MAX(chapter_id) FROM scenes WHERE story_id = ?", (story_id,))
    result = cursor.fetchone()
    conn.close()

    # Xác định chapter_id lớn nhất hiện tại
    max_chapter_id = result[0] if result and result[0] is not None else 0

    # Nếu max_chapter_id = 0 (chưa có dữ liệu), trả về luôn URL gốc ban đầu
    if max_chapter_id == 0:
        print(f"⚠️ Chưa có chapter nào trong DB cho story_id = {story_id}. Sử dụng URL gốc hiện tại.")
        return current_chapter_json_url
        
    # Nếu đã có dữ liệu, xác định chapter_id mới và tăng lên 1
    new_chapter_id = max_chapter_id + 1
    new_chapter_json_url = replace_chapter_in_url(current_chapter_json_url, new_chapter_id)
    
    return new_chapter_json_url

def count_total_row(
    table: str = "scenes",
    args_where: Optional[Iterable[str]] = None,
    show_console: bool = False,
    column_exists_fn: Optional[Callable[[str, str], bool]] = None,
    condition_formatter: Optional[Callable[[str], str]] = None,
) -> int:
    """
    Đếm tổng số dòng trong bảng có áp dụng điều kiện lọc WHERE.
    ex:
        args_where=["story_id != '' OR chapter_id != ''", "scene_type = 'sky'"]
    query where:
        WHERE 1 = 1 AND (story_id != '' OR chapter_id != '') AND scene_type = 'sky'
    """
    query_where = _build_where_clause(
      args_where=args_where,
      table=table,
      column_exists_fn=column_exists_fn or check_column_exists,
      condition_formatter=condition_formatter,
    )

    if show_console:
        print(f"Câu lệnh query_where: {query_where}")

    conn, cursor = connect_db()
    try:
        cursor.execute(f"SELECT COUNT(*) FROM `{table}`{query_where}")
        result = cursor.fetchone()
        count = result[0] if result else 0
        print(f"Số lượng dòng hiện có trong Table {table}: {count}")
        return count
    except Exception as e:
        print(f"Lỗi thực thi câu lệnh SQL: {e}")
        return 0
    finally:
        conn.close()

def get_images_from_db(
  table:str = "scenes",
  limit: int = 10,
  args_where: Optional[Iterable[str]] = None,
  column_exists_fn: Optional[Callable[[str, str], bool]] = None,
  condition_formatter: Optional[Callable[[str], str]] = None,
) -> list[str]:
    """
    Lấy danh sách đường dẫn ảnh ngẫu nhiên từ database.
    ex: 
        arg_where=["story_id != '' OR chapter_id != ''", "scene_type = 'sky'"]
        query where: WHERE 1 = 1 AND (story_id != '' OR chapter_id != '') AND scene_type = 'sky'
    """

    query_where = _build_where_clause(
        args_where=args_where,
        table=table,
        column_exists_fn=column_exists_fn,
        condition_formatter=condition_formatter,
    )

    sql = f"SELECT * FROM {table}{query_where} LIMIT ?"

    conn, cursor = connect_db()
    try:
        cursor.execute(sql, (limit,))
        rows = cursor.fetchall()
    finally:
        conn.close()

    return [row for row in rows]

def delete_rows(
    table: str = "scenes",
    args_where: Optional[Iterable[str]] = None,
    show_console: bool = False,
    allow_delete_all: bool = False,
    column_exists_fn: Optional[Callable[[str, str], bool]] = None,
    condition_formatter: Optional[Callable[[str], str]] = None,
) -> int:
    """
    Xóa các dòng trong bảng theo điều kiện lọc WHERE.
    Trả về số dòng đã bị xóa.
    """
    if not table or not table.strip():
        print("Lỗi: Tên bảng không được để trống.")
        return 0

    # Chặn xóa toàn bộ bảng nếu không truyền điều kiện lọc và chưa bật allow_delete_all
    if not args_where and not allow_delete_all:
        print("Cảnh báo: Thiếu args_where. Đặt allow_delete_all=True nếu muốn xóa toàn bộ bảng.")
        return 0

    query_where = _build_where_clause(
        args_where=args_where,
        table=table,
        column_exists_fn=column_exists_fn or check_column_exists,
        condition_formatter=condition_formatter,
    )

    sql = f"DELETE FROM `{table}`{query_where}"
    if show_console:
        print(f"Câu lệnh SQL: {sql}")

    conn, cursor = connect_db()
    try:
        cursor.execute(sql)
        deleted_count = cursor.rowcount if cursor.rowcount is not None else 0
        conn.commit()
        print(f"Đã xóa {deleted_count} dòng khỏi bảng {table}.")
        return deleted_count
    except Exception as e:
        conn.rollback()
        print(f"Lỗi khi xóa dữ liệu từ bảng {table}: {e}")
        return 0
    finally:
        conn.close()

def new_table():
    conn, cursor = connect_db()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS replied_comments (
            comment_id TEXT PRIMARY KEY,
            user_name TEXT,
            message TEXT,
            replied_at TEXT
        )
    """)
    conn.commit()
    conn.close()
