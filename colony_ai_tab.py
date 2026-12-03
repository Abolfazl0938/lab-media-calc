import os
import cv2
import json
import tempfile
import numpy as np
from datetime import datetime
from pathlib import Path
import flet as ft

# مسیر مدل آموزش‌دیده
MODEL_PATH = r"D:\Programing\lab-media-calc\ai_module\best_colony_model.pt"

# رنگ‌های مشخص برای هر کلاس جهت هماهنگی بصری (BGR)
CLASS_COLORS = {
    "B.subtilis": (255, 100, 50),  # آبی فیروزه‌ای
    "C.albicans": (50, 200, 255),  # زرد روشن
    "E.coli": (50, 50, 230),  # قرمز
    "P.aeruginosa": (200, 50, 200),  # بنفش
    "S.aureus": (50, 220, 50),  # سبز
}
DEFAULT_COLOR = (200, 200, 200)


def build_colony_ai_tab(page: ft.Page) -> ft.Control:
    temp_dir = tempfile.gettempdir()
    preview_cache_path = os.path.join(temp_dir, "lab_colony_preview.jpg")

    selected_image_path = {"path": None}
    model_holder = {"model": None}

    def get_model():
        if model_holder["model"] is None:
            if not os.path.exists(MODEL_PATH):
                raise FileNotFoundError(f"فایل مدل در مسیر زیر یافت نشد:\n{MODEL_PATH}")
            from ultralytics import YOLO

            model_holder["model"] = YOLO(MODEL_PATH)
        return model_holder["model"]

    # ------------------ المان‌های رابط کاربری ------------------
    status_text = ft.Text(
        "لطفاً یک تصویر از پلیت کشت میکروبی انتخاب کنید.",
        size=13,
        weight=ft.FontWeight.W_500,
        color=ft.Colors.GREY_700,
    )

    img_preview = ft.Image(
        src="",
        visible=False,
        fit="contain",
        border_radius=10,
        height=300,
    )

    results_container = ft.Column(spacing=6, visible=False)
    progress_ring = ft.ProgressRing(visible=False, width=24, height=24, stroke_width=3)

    # 1. بخش راهنمای عکاسی استاندارد
    is_dark = page.theme_mode == ft.ThemeMode.DARK
    guide_card = ft.Container(
        content=ft.Column(
            spacing=4,
            controls=[
                ft.Row(
                    controls=[
                        ft.Icon(
                            ft.Icons.LIGHTBULB_OUTLINE,
                            color=(
                                ft.Colors.AMBER_800
                                if not is_dark
                                else ft.Colors.AMBER_300
                            ),
                            size=18,
                        ),
                        ft.Text(
                            "اصول عکس‌برداری استاندارد جهت دقت حداکثری",
                            weight=ft.FontWeight.BOLD,
                            size=13,
                            color=(
                                ft.Colors.AMBER_900
                                if not is_dark
                                else ft.Colors.AMBER_200
                            ),
                        ),
                    ]
                ),
                ft.Text(
                    "• دوربین کاملاً عمود بر پلیت (زاویه ۹۰ درجه) باشد.",
                    size=11,
                    color=ft.Colors.BLACK if not is_dark else ft.Colors.WHITE,
                ),
                ft.Text(
                    "• از نور ملایم استفاده کنید و از بازتاب مستقیم نور روی ژل بپرهیزید.",
                    size=11,
                    color=ft.Colors.BLACK if not is_dark else ft.Colors.WHITE,
                ),
                ft.Text(
                    "• ترجیحاً از پس‌زمینه تیره و مات در زیر پلیت استفاده کنید.",
                    size=11,
                    color=ft.Colors.BLACK if not is_dark else ft.Colors.WHITE,
                ),
                ft.Text(
                    "• کل پلیت در مرکز کادر قرار گیرد و فوکوس واضح باشد.",
                    size=11,
                    color=ft.Colors.BLACK if not is_dark else ft.Colors.WHITE,
                ),
            ],
        ),
        padding=12,
        border_radius=8,
        bgcolor=ft.Colors.AMBER_50 if not is_dark else ft.Colors.BLUE_GREY_900,
    )

    btn_run_ai_ref = {"disabled": True}

    # 2. منطق انتخاب فایل (تعریف به عنوان سرویس مستقل بدون رندر ویجت خطادار)
    def on_file_picked(e: ft.FilePickerResultEvent):
        if e.files and len(e.files) > 0:
            file_path = e.files[0].path
            selected_image_path["path"] = file_path

            img_preview.src = file_path
            img_preview.visible = True
            status_text.value = f"تصویر انتخاب شد: {os.path.basename(file_path)}"
            status_text.color = ft.Colors.GREEN_700

            btn_run_ai_ref["disabled"] = False
            btn_run_ai_container.bgcolor = ft.Colors.TEAL_600
            results_container.visible = False
            page.update()

    file_picker = ft.FilePicker(on_result=on_file_picked)
    # ثبت ایمن به عنوان سرویس بدون افزودن به ویجت‌های رندری
    try:
        if hasattr(page, "services") and file_picker not in page.services:
            page.services.append(file_picker)
    except Exception:
        pass

    # 3. پردازش تصویر و اجرای مدل YOLO
    def process_and_detect(e):
        if not selected_image_path["path"] or btn_run_ai_ref["disabled"]:
            return

        btn_run_ai_ref["disabled"] = True
        btn_run_ai_container.bgcolor = ft.Colors.GREY_400
        progress_ring.visible = True
        status_text.value = "در حال تحلیل و شمارش هوشمند کلنی‌ها..."
        status_text.color = ft.Colors.BLUE_600
        page.update()

        try:
            model = get_model()
            img_path = selected_image_path["path"]
            img = cv2.imread(img_path)
            if img is None:
                raise ValueError("فایل تصویر قابل پردازش نیست.")

            results = model.predict(source=img, imgsz=800, conf=0.25, verbose=False)
            boxes = results[0].boxes
            names = model.names

            class_counts = {}
            colony_sizes = []
            annotated_img = img.copy()

            for box in boxes:
                cls_id = int(box.cls[0].item())
                cls_name = names.get(cls_id, f"Class_{cls_id}")
                class_counts[cls_name] = class_counts.get(cls_name, 0) + 1

                x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
                w_box = x2 - x1
                h_box = y2 - y1
                area = w_box * h_box
                colony_sizes.append(area)

                color = CLASS_COLORS.get(cls_name, DEFAULT_COLOR)
                cv2.rectangle(annotated_img, (x1, y1), (x2, y2), color, 2)

                cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
                cv2.circle(annotated_img, (cx, cy), 3, color, -1)

            legend_y = 30
            for c_name, count in class_counts.items():
                c_color = CLASS_COLORS.get(c_name, DEFAULT_COLOR)
                cv2.rectangle(
                    annotated_img, (15, legend_y - 14), (35, legend_y + 4), c_color, -1
                )
                text = f"{c_name}: {count}"
                cv2.putText(
                    annotated_img,
                    text,
                    (42, legend_y),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (255, 255, 255),
                    2,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    annotated_img,
                    text,
                    (42, legend_y),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (0, 0, 0),
                    1,
                    cv2.LINE_AA,
                )
                legend_y += 28

            cv2.imwrite(preview_cache_path, annotated_img)
            img_preview.src = f"{preview_cache_path}?t={datetime.now().timestamp()}"

            total_colonies = len(boxes)
            avg_size = int(np.mean(colony_sizes)) if colony_sizes else 0
            current_time = datetime.now().strftime("%Y/%m/%d - %H:%M")

            summary_rows = [
                ft.DataRow(
                    cells=[
                        ft.DataCell(ft.Text(name, weight=ft.FontWeight.BOLD, size=12)),
                        ft.DataCell(ft.Text(str(cnt), size=12)),
                        ft.DataCell(
                            ft.Text(
                                (
                                    f"{round((cnt/total_colonies)*100, 1)}%"
                                    if total_colonies > 0
                                    else "0%"
                                ),
                                size=12,
                            )
                        ),
                    ]
                )
                for name, cnt in class_counts.items()
            ]

            results_container.controls = [
                ft.Divider(height=8),
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text(
                            f"مجموع کلنی‌های شمارش‌شده: {total_colonies}",
                            weight=ft.FontWeight.BOLD,
                            size=13,
                            color=ft.Colors.BLUE_700,
                        ),
                        ft.Text(
                            f"زمان: {current_time}",
                            size=11,
                            color=ft.Colors.GREY_600,
                        ),
                    ],
                ),
                ft.Text(
                    f"میانگین مساحت کادر هر کلنی: ~{avg_size} پیکسل مربع",
                    size=11,
                    color=ft.Colors.GREY_700,
                ),
                ft.DataTable(
                    columns=[
                        ft.DataColumn(ft.Text("گونه شناسایی‌شده", size=12)),
                        ft.DataColumn(ft.Text("تعداد", size=12)),
                        ft.DataColumn(ft.Text("درصد تراکم", size=12)),
                    ],
                    rows=summary_rows,
                ),
            ]
            results_container.visible = True
            status_text.value = "تحلیل با موفقیت انجام شد."
            status_text.color = ft.Colors.GREEN_700

        except Exception as ex:
            status_text.value = f"خطا در تحلیل: {str(ex)}"
            status_text.color = ft.Colors.RED_600
        finally:
            progress_ring.visible = False
            btn_run_ai_ref["disabled"] = False
            btn_run_ai_container.bgcolor = ft.Colors.TEAL_600
            page.update()

    btn_pick_container = ft.Container(
        content=ft.Row(
            alignment=ft.MainAxisAlignment.CENTER,
            controls=[
                ft.Icon(
                    ft.Icons.ADD_PHOTO_ALTERNATE_OUTLINED,
                    color=ft.Colors.WHITE,
                    size=16,
                ),
                ft.Text(
                    "انتخاب تصویر پلیت",
                    color=ft.Colors.WHITE,
                    weight=ft.FontWeight.BOLD,
                    size=12,
                ),
            ],
            spacing=6,
        ),
        bgcolor=ft.Colors.BLUE_600,
        border_radius=6,
        padding=8,
        ink=True,
        on_click=lambda _: file_picker.pick_files(
            dialog_title="انتخاب عکس پلیت کشت میکروبی",
            allowed_extensions=["jpg", "jpeg", "png", "bmp", "webp"],
        ),
    )

    btn_run_ai_container = ft.Container(
        content=ft.Row(
            alignment=ft.MainAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.AUTO_AWESOME, color=ft.Colors.WHITE, size=16),
                ft.Text(
                    "شروع تحلیل هوشمند",
                    color=ft.Colors.WHITE,
                    weight=ft.FontWeight.BOLD,
                    size=12,
                ),
            ],
            spacing=6,
        ),
        bgcolor=ft.Colors.GREY_400,
        border_radius=6,
        padding=8,
        ink=True,
        on_click=process_and_detect,
    )

    return ft.ListView(
        expand=True,
        spacing=10,
        padding=10,
        controls=[
            guide_card,
            ft.Row(
                spacing=8,
                controls=[btn_pick_container, btn_run_ai_container, progress_ring],
                alignment=ft.MainAxisAlignment.START,
            ),
            status_text,
            img_preview,
            results_container,
            ft.Container(height=20),
        ],
    )
