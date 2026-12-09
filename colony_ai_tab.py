import os
import cv2
import json
import base64
import asyncio
import numpy as np
from datetime import datetime
from pathlib import Path
import flet as ft

# مسیر مدل آموزش‌دیده
MODEL_PATH = r"D:\Programing\lab-media-calc\ai_module\best_colony_model.pt"

CLASS_COLORS = {
    "B.subtilis": (255, 100, 50),
    "C.albicans": (50, 200, 255),
    "E.coli": (50, 50, 230),
    "P.aeruginosa": (200, 50, 200),
    "S.aureus": (50, 220, 50),
}
DEFAULT_COLOR = (200, 200, 200)


def build_colony_ai_tab(page: ft.Page) -> ft.Control:
    user_data_dir = Path(
        os.getenv("FLET_APP_STORAGE_DATA") or (Path.home() / ".lab_media_calc")
    )
    user_data_dir.mkdir(parents=True, exist_ok=True)
    json_log_path = user_data_dir / "colony_ai_history.json"

    selected_image_path = {"path": None}
    current_annotated_base64 = {"data": None}
    model_holder = {"model": None}

    def get_model():
        if model_holder["model"] is None:
            if not os.path.exists(MODEL_PATH):
                raise FileNotFoundError(f"فایل مدل در مسیر زیر یافت نشد:\n{MODEL_PATH}")
            from ultralytics import YOLO

            model_holder["model"] = YOLO(MODEL_PATH)
        return model_holder["model"]

    # ------------------ المان‌های UI وضعیت و پیش‌نمایش ------------------
    status_text = ft.Text(
        "لطفاً یک تصویر از پلیت کشت میکروبی انتخاب کنید.",
        size=13,
        weight=ft.FontWeight.W_500,
        color=ft.Colors.GREY_700,
    )

    img_preview = ft.Image(
        src="",
        fit="contain",
        border_radius=10,
    )

    image_viewer = ft.Container(
        content=ft.InteractiveViewer(
            min_scale=0.8,
            max_scale=8.0,
            boundary_margin=ft.Margin(left=20, top=20, right=20, bottom=20),
            content=img_preview,
        ),
        height=340,
        bgcolor=ft.Colors.GREY_900,
        border_radius=10,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
        visible=False,
    )

    results_container = ft.Column(spacing=6, visible=False)
    progress_ring = ft.ProgressRing(visible=False, width=24, height=24, stroke_width=3)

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
                    color=ft.Colors.GREY_900 if not is_dark else ft.Colors.GREY_100,
                ),
                ft.Text(
                    "• از نور ملایم استفاده کنید و از بازتاب مستقیم نور روی ژل بپرهیزید.",
                    size=11,
                    color=ft.Colors.GREY_900 if not is_dark else ft.Colors.GREY_100,
                ),
                ft.Text(
                    "• ترجیحاً از پس‌زمینه تیره و مات در زیر پلیت استفاده کنید.",
                    size=11,
                    color=ft.Colors.GREY_900 if not is_dark else ft.Colors.GREY_100,
                ),
            ],
        ),
        padding=12,
        border_radius=8,
        bgcolor=ft.Colors.AMBER_50 if not is_dark else ft.Colors.BLUE_GREY_900,
    )

    btn_run_ai_ref = {"disabled": True}
    file_picker = ft.FilePicker()
    save_file_picker = ft.FilePicker()

    try:
        if hasattr(page, "services"):
            if file_picker not in page.services:
                page.services.append(file_picker)
            if save_file_picker not in page.services:
                page.services.append(save_file_picker)
    except Exception:
        pass

    async def pick_image_clicked(e):
        try:
            files = await file_picker.pick_files(
                dialog_title="انتخاب عکس پلیت کشت میکروبی",
                allowed_extensions=["jpg", "jpeg", "png", "bmp", "webp"],
                allow_multiple=False,
            )
            if files and len(files) > 0:
                file_path = files[0].path
                selected_image_path["path"] = file_path

                with open(file_path, "rb") as f:
                    b64_str = base64.b64encode(f.read()).decode("utf-8")

                current_annotated_base64["data"] = b64_str
                img_preview.src = f"data:image/jpeg;base64,{b64_str}"
                image_viewer.visible = True

                status_text.value = f"تصویر انتخاب شد: {os.path.basename(file_path)}"
                status_text.color = ft.Colors.GREEN_700

                btn_run_ai_ref["disabled"] = False
                btn_run_ai_container.bgcolor = ft.Colors.TEAL_600
                results_container.visible = False
                page.update()
        except Exception as ex:
            status_text.value = f"خطا در انتخاب فایل: {str(ex)}"
            status_text.color = ft.Colors.RED_600
            page.update()

    async def save_annotated_image(e):
        if not current_annotated_base64["data"]:
            return
        try:
            img_bytes = base64.b64decode(current_annotated_base64["data"])
            default_name = (
                f"colony_result_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
            )
            await save_file_picker.save_file(
                dialog_title="ذخیره تصویر تحلیل‌شده",
                file_name=default_name,
                src_bytes=img_bytes,
            )
        except Exception as ex:
            status_text.value = f"خطا در ذخیره تصویر: {str(ex)}"
            status_text.color = ft.Colors.RED_600
            page.update()

    def run_yolo_inference(img_path):
        model = get_model()
        img = cv2.imread(img_path)
        if img is None:
            raise ValueError("فایل تصویر قابل بازخوانی نیست.")

        results = model.predict(source=img, imgsz=800, conf=0.25, verbose=False)
        boxes = results[0].boxes
        names = model.names

        class_counts = {}
        colony_sizes = []
        confidence_sums = {}
        annotated_img = img.copy()

        for box in boxes:
            cls_id = int(box.cls[0].item())
            cls_name = names.get(cls_id, f"Class_{cls_id}")
            conf = float(box.conf[0].item())

            class_counts[cls_name] = class_counts.get(cls_name, 0) + 1
            confidence_sums[cls_name] = confidence_sums.get(cls_name, 0.0) + conf

            x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
            w_box = x2 - x1
            h_box = y2 - y1
            colony_sizes.append(w_box * h_box)

            color = CLASS_COLORS.get(cls_name, DEFAULT_COLOR)
            cv2.rectangle(annotated_img, (x1, y1), (x2, y2), color, 2)

            label_text = f"{cls_name} {int(conf * 100)}%"
            cv2.putText(
                annotated_img,
                label_text,
                (x1, max(y1 - 8, 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                color,
                2,
                cv2.LINE_AA,
            )

        total_colonies = len(boxes)
        avg_size = int(np.mean(colony_sizes)) if colony_sizes else 0
        current_time = datetime.now().strftime("%Y/%m/%d - %H:%M")

        _, buffer = cv2.imencode(".jpg", annotated_img)
        img_base64 = base64.b64encode(buffer).decode("utf-8")

        return (
            total_colonies,
            avg_size,
            current_time,
            class_counts,
            confidence_sums,
            img_base64,
        )

    async def process_and_detect(e):
        if not selected_image_path["path"] or btn_run_ai_ref["disabled"]:
            return

        btn_run_ai_ref["disabled"] = True
        btn_run_ai_container.bgcolor = ft.Colors.GREY_400
        progress_ring.visible = True
        status_text.value = (
            "⏳ در حال تحلیل و شمارش هوشمند کلنی‌ها (لطفاً صبور باشید)..."
        )
        status_text.color = ft.Colors.BLUE_600
        page.update()

        try:
            img_path = selected_image_path["path"]
            (
                total_colonies,
                avg_size,
                current_time,
                class_counts,
                confidence_sums,
                annotated_base64,
            ) = await asyncio.to_thread(run_yolo_inference, img_path)

            current_annotated_base64["data"] = annotated_base64

            analysis_record = {
                "timestamp": current_time,
                "image_name": os.path.basename(img_path),
                "total_colonies": total_colonies,
                "avg_size": avg_size,
                "annotated_image": annotated_base64,
                "details": {},
            }

            summary_rows = []
            for name, cnt in class_counts.items():
                avg_conf = (confidence_sums[name] / cnt) * 100 if cnt > 0 else 0
                percentage = (cnt / total_colonies) * 100 if total_colonies > 0 else 0

                analysis_record["details"][name] = {
                    "count": cnt,
                    "avg_confidence_percent": round(avg_conf, 1),
                    "density_percent": round(percentage, 1),
                }

                summary_rows.append(
                    ft.DataRow(
                        cells=[
                            ft.DataCell(
                                ft.Text(name, weight=ft.FontWeight.BOLD, size=12)
                            ),
                            ft.DataCell(ft.Text(str(cnt), size=12)),
                            ft.DataCell(ft.Text(f"{round(avg_conf, 1)}%", size=12)),
                            ft.DataCell(ft.Text(f"{round(percentage, 1)}%", size=12)),
                        ]
                    )
                )

            try:
                logs = []
                if os.path.exists(json_log_path):
                    with open(json_log_path, "r", encoding="utf-8") as f:
                        logs = json.load(f)
                logs.insert(0, analysis_record)
                with open(json_log_path, "w", encoding="utf-8") as f:
                    json.dump(logs, f, ensure_ascii=False)
            except Exception as ex:
                print(f"Log save error: {ex}")

            img_preview.src = f"data:image/jpeg;base64,{annotated_base64}"
            image_viewer.visible = True

            save_btn_custom = ft.Container(
                content=ft.Row(
                    controls=[
                        ft.Icon(ft.Icons.SAVE_ALT, size=14, color=ft.Colors.WHITE),
                        ft.Text(
                            "ذخیره تصویر نهایی",
                            size=11,
                            color=ft.Colors.WHITE,
                            weight=ft.FontWeight.BOLD,
                        ),
                    ],
                    spacing=4,
                    alignment=ft.MainAxisAlignment.CENTER,
                ),
                bgcolor=ft.Colors.BLUE_700,
                padding=6,
                border_radius=6,
                ink=True,
                on_click=save_annotated_image,
            )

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
                            f"زمان: {current_time}", size=11, color=ft.Colors.GREY_600
                        ),
                    ],
                ),
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text(
                            f"میانگین مساحت کادر: ~{avg_size} px²",
                            size=11,
                            color=ft.Colors.GREY_700,
                        ),
                        save_btn_custom,
                    ],
                ),
                ft.DataTable(
                    columns=[
                        ft.DataColumn(ft.Text("گونه", size=12)),
                        ft.DataColumn(ft.Text("تعداد", size=12)),
                        ft.DataColumn(ft.Text("دقت", size=12)),
                        ft.DataColumn(ft.Text("تراکم", size=12)),
                    ],
                    rows=summary_rows,
                ),
            ]
            results_container.visible = True
            status_text.value = "✔ تحلیل با موفقیت انجام شد و در آرشیو ثبت گردید."
            status_text.color = ft.Colors.GREEN_700

        except Exception as ex:
            status_text.value = f"❌ خطا در تحلیل: {str(ex)}"
            status_text.color = ft.Colors.RED_600
        finally:
            progress_ring.visible = False
            btn_run_ai_ref["disabled"] = False
            btn_run_ai_container.bgcolor = ft.Colors.TEAL_600
            page.update()

    # ------------------ پنل اختصاصی سوابق درون صفحه (کاملاً استاندارد و بدون border) ------------------
    history_list_col = ft.Column(spacing=8, scroll=ft.ScrollMode.AUTO, height=360)

    def restore_from_history(b64, name, details, t_str):
        if b64:
            current_annotated_base64["data"] = b64
            img_preview.src = f"data:image/jpeg;base64,{b64}"
            image_viewer.visible = True

        summary_rows = []
        total_c = sum(d["count"] for d in details.values()) if details else 0
        for name_cls, d in details.items():
            summary_rows.append(
                ft.DataRow(
                    cells=[
                        ft.DataCell(
                            ft.Text(name_cls, weight=ft.FontWeight.BOLD, size=12)
                        ),
                        ft.DataCell(ft.Text(str(d.get("count", 0)), size=12)),
                        ft.DataCell(
                            ft.Text(f"{d.get('avg_confidence_percent', 0)}%", size=12)
                        ),
                        ft.DataCell(
                            ft.Text(f"{d.get('density_percent', 0)}%", size=12)
                        ),
                    ]
                )
            )

        save_btn_custom = ft.Container(
            content=ft.Row(
                controls=[
                    ft.Icon(ft.Icons.SAVE_ALT, size=14, color=ft.Colors.WHITE),
                    ft.Text(
                        "ذخیره تصویر نهایی",
                        size=11,
                        color=ft.Colors.WHITE,
                        weight=ft.FontWeight.BOLD,
                    ),
                ],
                spacing=4,
                alignment=ft.MainAxisAlignment.CENTER,
            ),
            bgcolor=ft.Colors.BLUE_700,
            padding=6,
            border_radius=6,
            ink=True,
            on_click=save_annotated_image,
        )

        results_container.controls = [
            ft.Divider(height=8),
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(
                        f"مجموع کلنی‌های شمارش‌شده (از آرشیو): {total_c}",
                        weight=ft.FontWeight.BOLD,
                        size=13,
                        color=ft.Colors.BLUE_700,
                    ),
                    ft.Text(f"زمان: {t_str}", size=11, color=ft.Colors.GREY_600),
                ],
            ),
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(
                        f"تصویر بایگانی‌شده: {name}", size=11, color=ft.Colors.GREY_700
                    ),
                    save_btn_custom,
                ],
            ),
            ft.DataTable(
                columns=[
                    ft.DataColumn(ft.Text("گونه", size=12)),
                    ft.DataColumn(ft.Text("تعداد", size=12)),
                    ft.DataColumn(ft.Text("دقت", size=12)),
                    ft.DataColumn(ft.Text("تراکم", size=12)),
                ],
                rows=summary_rows,
            ),
        ]
        results_container.visible = True
        status_text.value = f"✔ سابقه مربوط به {name} بارگذاری شد."
        status_text.color = ft.Colors.GREEN_700

        history_panel.visible = False
        page.update()

    def delete_history_item(index_to_delete):
        try:
            if os.path.exists(json_log_path):
                with open(json_log_path, "r", encoding="utf-8") as f:
                    logs = json.load(f)
                if 0 <= index_to_delete < len(logs):
                    logs.pop(index_to_delete)
                    with open(json_log_path, "w", encoding="utf-8") as f:
                        json.dump(logs, f, ensure_ascii=False)
                load_logs_into_view()
                page.update()
        except Exception as ex:
            print(f"Delete history error: {ex}")

    def load_logs_into_view():
        history_list_col.controls.clear()
        if not os.path.exists(json_log_path):
            history_list_col.controls.append(
                ft.Text("هنوز هیچ سابقه تحلیلی ثبت نشده است.", size=12)
            )
            return

        try:
            with open(json_log_path, "r", encoding="utf-8") as f:
                logs = json.load(f)

            if not logs:
                history_list_col.controls.append(
                    ft.Text("سابقه تحلیلی خالی است.", size=12)
                )
                return

            for idx, item in enumerate(logs):
                t_str = item.get("timestamp", "")
                img_name = item.get("image_name", "")
                total_c = item.get("total_colonies", 0)
                b64_img = item.get("annotated_image", "")
                details_dict = item.get("details", {})

                def make_restore_closure(b64, name, det, t):
                    return lambda ev: restore_from_history(b64, name, det, t)

                def make_delete_closure(record_index):
                    return lambda ev: delete_history_item(record_index)

                # نمایش تصویر بندانگشتی در کنار اطلاعات سابقه
                thumb = ft.Container(
                    content=ft.Image(
                        src=f"data:image/jpeg;base64,{b64_img}" if b64_img else "",
                        width=60,
                        height=60,
                        fit="cover",
                        border_radius=6,
                    ),
                    width=60,
                    height=60,
                    border_radius=6,
                    bgcolor=ft.Colors.GREY_800,
                )

                view_btn = ft.Container(
                    content=ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.VISIBILITY, size=13, color=ft.Colors.WHITE
                            ),
                            ft.Text(
                                "مشاهده",
                                size=11,
                                color=ft.Colors.WHITE,
                                weight=ft.FontWeight.BOLD,
                            ),
                        ],
                        spacing=3,
                        alignment=ft.MainAxisAlignment.CENTER,
                    ),
                    bgcolor=ft.Colors.TEAL_600,
                    padding=6,
                    border_radius=6,
                    ink=True,
                    on_click=make_restore_closure(
                        b64_img, img_name, details_dict, t_str
                    ),
                )

                delete_btn = ft.IconButton(
                    icon=ft.Icons.DELETE_OUTLINE,
                    icon_color=ft.Colors.RED_400,
                    icon_size=18,
                    tooltip="حذف این سابقه",
                    on_click=make_delete_closure(idx),
                )

                row_card = ft.Container(
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Row(
                                spacing=8,
                                controls=[
                                    thumb,
                                    ft.Column(
                                        spacing=2,
                                        alignment=ft.MainAxisAlignment.CENTER,
                                        controls=[
                                            ft.Text(
                                                f"📸 {img_name}",
                                                weight=ft.FontWeight.BOLD,
                                                size=12,
                                            ),
                                            ft.Text(
                                                f"زمان: {t_str}",
                                                size=10,
                                                color=ft.Colors.GREY_600,
                                            ),
                                            ft.Text(
                                                f"تعداد: {total_c} کلنی",
                                                size=11,
                                                color=ft.Colors.BLUE_600,
                                                weight=ft.FontWeight.BOLD,
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                            ft.Row(
                                spacing=2,
                                controls=[view_btn, delete_btn],
                            ),
                        ],
                    ),
                    padding=6,
                    border_radius=8,
                    bgcolor=ft.Colors.GREY_100 if not is_dark else ft.Colors.GREY_900,
                )
                history_list_col.controls.append(row_card)
        except Exception as ex:
            history_list_col.controls.append(
                ft.Text(f"خطا در خواندن سوابق: {ex}", color=ft.Colors.RED)
            )

    def toggle_history_panel(e):
        history_panel.visible = not history_panel.visible
        if history_panel.visible:
            load_logs_into_view()
            status_text.value = "📂 پنل سوابق تحلیل باز شد."
        page.update()

    def close_history_panel_btn(e):
        history_panel.visible = False
        page.update()

    # پنل سوابق طراحی‌شده دقیقاً مطابق با الگوی بقیه تب‌های برنامه (بدون border و فقط با border_radius)
    history_panel = ft.Container(
        content=ft.Column(
            spacing=8,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Row(
                            spacing=6,
                            controls=[
                                ft.Icon(
                                    ft.Icons.HISTORY,
                                    color=ft.Colors.INDIGO_600,
                                    size=20,
                                ),
                                ft.Text(
                                    "آرشیو سوابق تحلیل‌های هوشمند",
                                    weight=ft.FontWeight.BOLD,
                                    size=13,
                                ),
                            ],
                        ),
                        ft.IconButton(
                            ft.Icons.CLOSE,
                            icon_size=18,
                            on_click=close_history_panel_btn,
                        ),
                    ],
                ),
                ft.Divider(height=1),
                history_list_col,
            ],
        ),
        padding=10,
        border_radius=10,
        bgcolor=ft.Colors.BLUE_GREY_50 if not is_dark else ft.Colors.GREY_800,
        visible=False,
    )

    # ------------------ دکمه‌های کنترلی اصلی ------------------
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
        on_click=pick_image_clicked,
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

    btn_history_container = ft.Container(
        content=ft.Row(
            alignment=ft.MainAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.HISTORY, color=ft.Colors.WHITE, size=16),
                ft.Text(
                    "آرشیو سوابق",
                    color=ft.Colors.WHITE,
                    weight=ft.FontWeight.BOLD,
                    size=12,
                ),
            ],
            spacing=6,
        ),
        bgcolor=ft.Colors.INDIGO_600,
        border_radius=6,
        padding=8,
        ink=True,
        on_click=toggle_history_panel,
    )

    return ft.ListView(
        expand=True,
        spacing=10,
        padding=10,
        controls=[
            guide_card,
            ft.Row(
                spacing=8,
                controls=[
                    btn_pick_container,
                    btn_run_ai_container,
                    btn_history_container,
                    progress_ring,
                ],
                alignment=ft.MainAxisAlignment.START,
                wrap=True,
            ),
            status_text,
            history_panel,
            image_viewer,
            results_container,
            ft.Container(height=20),
        ],
    )
