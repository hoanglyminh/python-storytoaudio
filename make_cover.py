from functions.image import create_transparent_overlay

if __name__ == "__main__":
    # Xuất dạng ngang (1344x768)
    create_transparent_overlay(
        file_name="title_overlay_landscape.png",
        orientation="landscape",
        title="HÀNH TRÌNH HUYỀN THOẠI VƯỢT QUA BÓNG ĐÊM VÔ TẬN",
        chapter="CHƯƠNG 1: Bắt Đầu Từ Bóng Đêm Sâu Thẳm Nhất",
    )

    # Xuất dạng đứng (768x1344)
    create_transparent_overlay(
        file_name="title_overlay_portrait.png",
        orientation="portrait",
        title="HÀNH TRÌNH HUYỀN THOẠI VƯỢT QUA BÓNG ĐÊM",
        chapter="CHƯƠNG 1: Bắt Đầu Từ Bóng Đêm Sâu Thẳm",
    )