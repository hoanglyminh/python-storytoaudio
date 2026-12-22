import os
from functions.database import connect_db, delete_rows
from functions.utils import remove_temp_file

def clean_missing_image_rows(table: str = "scenes", show_console: bool = False) -> int:
    """
    Quét toàn bộ bảng, kiểm tra file ở cột image_path có tồn tại không.
    Nếu không tồn tại (hoặc image_path rỗng/NULL) thì xóa row theo id.
    Trả về tổng số dòng đã xóa.
    """
    conn, cursor = connect_db()
    try:
        cursor.execute(f"SELECT id, image_path FROM `{table}`")
        rows = cursor.fetchall()
    finally:
        conn.close()

    deleted_total = 0
    for row_id, image_path in rows:
        # Coi là thiếu file nếu image_path rỗng/None hoặc đường dẫn không tồn tại trên ổ đĩa
        if not image_path or not os.path.exists(image_path):
            if show_console:
                print(f"Thiếu file -> Xóa id={row_id}, path={image_path!r}")
            deleted_total += delete_rows(
                table=table,
                args_where=[f"id = {row_id}"],
                show_console=False,
            )

    print(f"Hoàn tất kiểm tra {len(rows)} dòng. Đã xóa {deleted_total} dòng thiếu file.")
    return deleted_total

def clean_unreferenced_images(
    folder_path: str = "dataset/images",
    table: str = "scenes",
    show_console: bool = False,
) -> int:
    """
    Quét các file trong thư mục folder_path, đối chiếu với cột image_path trong database.
    Nếu file không có trong database thì xóa file đó.
    Trả về số file đã xóa.
    """
    if not os.path.isdir(folder_path):
        if show_console:
            print(f"Thư mục không tồn tại: {folder_path}")
        return 0

    conn, cursor = connect_db()
    try:
        cursor.execute(f"SELECT image_path FROM `{table}` WHERE image_path IS NOT NULL")
        rows = cursor.fetchall()
    finally:
        conn.close()

    # Chuẩn hóa đường dẫn bằng os.path.normpath để so sánh đồng nhất (vd: ./dataset/images/a.jpg == dataset/images/a.jpg)
    db_paths: set[str] = {
        os.path.normpath(row[0]) for row in rows if row and row[0]
    }

    deleted_count = 0
    for entry in os.scandir(folder_path):
        if not entry.is_file():
            continue

        file_path = os.path.normpath(entry.path)
        if file_path not in db_paths:
            if show_console:
                print(f"Không có trong DB -> Xóa file: {entry.path}")
            remove_temp_file(entry.path)
            deleted_count += 1

    print(
        f"Hoàn tất quét thư mục '{folder_path}'. Đã xóa {deleted_count} file không có trong DB."
    )
    return deleted_count

if __name__ == "__main__":
    
    clean_missing_image_rows(table="scenes", show_console=True)

    clean_unreferenced_images(
        folder_path="./dataset/images",
        table="scenes",
        show_console=True,
    )