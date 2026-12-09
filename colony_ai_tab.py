import os
import cv2
import json
import base64
import asyncio
import numpy as np
import io
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

try:
    import arabic_reshaper
    from bidi.algorithm import get_display as _bidi_get_display
except ImportError:
    arabic_reshaper = None
    _bidi_get_display = None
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
    ts_json_log_path = user_data_dir / "colony_timeseries_history.json"

    selected_image_path = {"path": None}
    current_annotated_base64 = {"data": None}
    current_report_text = {"text": ""}
    current_chart_png_bytes = {"data": None}
    model_holder = {"model": None}

    def get_model():
        if model_holder["model"] is None:
            if not os.path.exists(MODEL_PATH):
                raise FileNotFoundError(f"فایل مدل در مسیر زیر یافت نشد:\n{MODEL_PATH}")
            from ultralytics import YOLO

            model_holder["model"] = YOLO(MODEL_PATH)
        return model_holder["model"]

    def get_is_dark():
        """Resolve the active appearance across Flet versions and SYSTEM mode."""
        mode = getattr(page, "theme_mode", None)
        mode_name = str(getattr(mode, "value", mode) or "").strip().lower()
        if mode_name in ("dark", "thememode.dark"):
            return True
        if mode_name in ("light", "thememode.light"):
            return False

        # In SYSTEM mode, Flet may expose the client's platform brightness.
        brightness = getattr(page, "platform_brightness", None)
        brightness_name = (
            str(getattr(brightness, "value", brightness) or "").strip().lower()
        )
        if brightness_name in ("dark", "brightness.dark", "thememode.dark"):
            return True
        if brightness_name in ("light", "brightness.light", "thememode.light"):
            return False

        # Last-resort fallback for applications that set an explicit page background.
        bgcolor = getattr(page, "bgcolor", None)
        bg_name = str(getattr(bgcolor, "value", bgcolor) or "").strip().lower()
        if bg_name in ("black", "colors.black", "grey_900", "grey900", "#181818"):
            return True
        if bg_name in ("white", "colors.white", "grey_50", "grey50", "#ffffff"):
            return False
        if bg_name.startswith("#") and len(bg_name) in (4, 7):
            try:
                if len(bg_name) == 4:
                    rgb = [int(ch * 2, 16) for ch in bg_name[1:]]
                else:
                    rgb = [int(bg_name[i : i + 2], 16) for i in (1, 3, 5)]
                luminance = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255
                return luminance < 0.45
            except ValueError:
                pass
        return False

    is_dark = get_is_dark()
    # Explicit high-contrast palette for form controls/cards in both themes.
    ui_text = ft.Colors.GREY_100 if is_dark else ft.Colors.GREY_900
    ui_label = ft.Colors.GREY_300 if is_dark else ft.Colors.GREY_700
    ui_field_bg = ft.Colors.GREY_900 if is_dark else ft.Colors.WHITE
    ui_border = ft.Colors.BLUE_GREY_500 if is_dark else ft.Colors.BLUE_GREY_300
    ui_focused_border = ft.Colors.CYAN_300 if is_dark else ft.Colors.BLUE_700
    ui_card_bg = ft.Colors.GREY_900 if is_dark else ft.Colors.WHITE
    ui_card_border = ft.Colors.BLUE_GREY_700 if is_dark else ft.Colors.BLUE_GREY_200

    def shape_chart_text(text, fallback=None):
        """Shape RTL chart strings when optional libraries are installed."""
        value = str(text)
        has_rtl = any("\u0590" <= char <= "\u08ff" for char in value)
        if not has_rtl:
            return value
        if arabic_reshaper is None or _bidi_get_display is None:
            return str(fallback) if fallback is not None else value
        try:
            return _bidi_get_display(arabic_reshaper.reshape(value))
        except Exception:
            return str(fallback) if fallback is not None else value

    # ------------------ ابزارهای مشترک فایل ------------------
    file_picker = ft.FilePicker()
    save_file_picker = ft.FilePicker()
    save_report_picker = ft.FilePicker()
    save_chart_picker = ft.FilePicker()

    try:
        if hasattr(page, "services"):
            for s in [
                file_picker,
                save_file_picker,
                save_report_picker,
                save_chart_picker,
            ]:
                if s not in page.services:
                    page.services.append(s)
    except Exception:
        pass

    # ------------------ تابع تحلیل پایه YOLO ------------------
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

    # ==========================================================
    #                 بخش ۱: حالت تک تصویر (سابق)
    # ==========================================================
    single_status_text = ft.Text(
        "لطفاً یک تصویر از پلیت کشت میکروبی انتخاب کنید.",
        size=12,
        weight=ft.FontWeight.W_500,
        color=ft.Colors.GREY_700,
    )
    single_img_preview = ft.Image(src="", fit="contain", border_radius=10)
    single_image_viewer = ft.Container(
        content=ft.InteractiveViewer(
            min_scale=0.8,
            max_scale=8.0,
            boundary_margin=ft.Margin(left=20, top=20, right=20, bottom=20),
            content=single_img_preview,
        ),
        height=320,
        bgcolor=ft.Colors.GREY_900,
        border_radius=10,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
        visible=False,
    )
    single_results_container = ft.Column(spacing=6, visible=False)
    single_progress_ring = ft.ProgressRing(
        visible=False, width=22, height=22, stroke_width=3
    )
    btn_run_single_ref = {"disabled": True}

    async def single_pick_image(e):
        try:
            files = await file_picker.pick_files(
                dialog_title="انتخاب عکس پلیت کشت میکروبی",
                allowed_extensions=["jpg", "jpeg", "png", "bmp", "webp"],
                allow_multiple=False,
            )
            if files and len(files) > 0:
                p = files[0].path
                selected_image_path["path"] = p
                with open(p, "rb") as f:
                    b64_str = base64.b64encode(f.read()).decode("utf-8")
                current_annotated_base64["data"] = b64_str
                single_img_preview.src = f"data:image/jpeg;base64,{b64_str}"
                single_image_viewer.visible = True
                single_status_text.value = f"تصویر انتخاب شد: {os.path.basename(p)}"
                single_status_text.color = ft.Colors.GREEN_700
                btn_run_single_ref["disabled"] = False
                btn_run_single_container.bgcolor = ft.Colors.TEAL_600
                single_results_container.visible = False
                page.update()
        except Exception as ex:
            single_status_text.value = f"خطا در انتخاب فایل: {str(ex)}"
            single_status_text.color = ft.Colors.RED_600
            page.update()

    async def single_save_image(e):
        if not current_annotated_base64["data"]:
            return
        try:
            b_data = base64.b64decode(current_annotated_base64["data"])
            await save_file_picker.save_file(
                dialog_title="ذخیره تصویر تحلیل‌شده",
                file_name=f"colony_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg",
                src_bytes=b_data,
            )
        except Exception as ex:
            single_status_text.value = f"خطا در ذخیره تصویر: {ex}"
            page.update()

    async def single_process_ai(e):
        if not selected_image_path["path"] or btn_run_single_ref["disabled"]:
            return
        btn_run_single_ref["disabled"] = True
        btn_run_single_container.bgcolor = ft.Colors.GREY_400
        single_progress_ring.visible = True
        single_status_text.value = "⏳ در حال پردازش مدل هوش مصنوعی..."
        single_status_text.color = ft.Colors.BLUE_600
        page.update()

        try:
            p = selected_image_path["path"]
            total, avg_sz, cur_t, cls_cnt, conf_sum, ann_b64 = await asyncio.to_thread(
                run_yolo_inference, p
            )
            current_annotated_base64["data"] = ann_b64

            rec = {
                "timestamp": cur_t,
                "image_name": os.path.basename(p),
                "total_colonies": total,
                "avg_size": avg_sz,
                "annotated_image": ann_b64,
                "details": {},
            }
            s_rows = []
            for name, cnt in cls_cnt.items():
                avg_c = (conf_sum[name] / cnt) * 100 if cnt > 0 else 0
                pct = (cnt / total) * 100 if total > 0 else 0
                rec["details"][name] = {
                    "count": cnt,
                    "avg_confidence_percent": round(avg_c, 1),
                    "density_percent": round(pct, 1),
                }
                s_rows.append(
                    ft.DataRow(
                        cells=[
                            ft.DataCell(
                                ft.Text(name, weight=ft.FontWeight.BOLD, size=11)
                            ),
                            ft.DataCell(ft.Text(str(cnt), size=11)),
                            ft.DataCell(ft.Text(f"{round(avg_c, 1)}%", size=11)),
                            ft.DataCell(ft.Text(f"{round(pct, 1)}%", size=11)),
                        ]
                    )
                )

            try:
                logs = []
                if os.path.exists(json_log_path):
                    with open(json_log_path, "r", encoding="utf-8") as f:
                        logs = json.load(f)
                logs.insert(0, rec)
                with open(json_log_path, "w", encoding="utf-8") as f:
                    json.dump(logs, f, ensure_ascii=False)
            except Exception:
                pass

            single_img_preview.src = f"data:image/jpeg;base64,{ann_b64}"
            single_image_viewer.visible = True
            single_results_container.controls = [
                ft.Divider(height=6),
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text(
                            f"مجموع کلنی‌ها: {total}",
                            weight=ft.FontWeight.BOLD,
                            size=13,
                            color=ft.Colors.BLUE_700,
                        ),
                        ft.Text(f"زمان: {cur_t}", size=11, color=ft.Colors.GREY_600),
                    ],
                ),
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text(
                            f"میانگین مساحت: ~{avg_sz} px²",
                            size=11,
                            color=ft.Colors.GREY_700,
                        ),
                        ft.Container(
                            content=ft.Row(
                                [
                                    ft.Icon(
                                        ft.Icons.SAVE_ALT,
                                        size=13,
                                        color=ft.Colors.WHITE,
                                    ),
                                    ft.Text(
                                        "ذخیره تصویر", size=11, color=ft.Colors.WHITE
                                    ),
                                ],
                                spacing=4,
                            ),
                            bgcolor=ft.Colors.BLUE_700,
                            padding=6,
                            border_radius=6,
                            ink=True,
                            on_click=single_save_image,
                        ),
                    ],
                ),
                ft.DataTable(
                    columns=[
                        ft.DataColumn(ft.Text("گونه", size=11)),
                        ft.DataColumn(ft.Text("تعداد", size=11)),
                        ft.DataColumn(ft.Text("دقت", size=11)),
                        ft.DataColumn(ft.Text("تراکم", size=11)),
                    ],
                    rows=s_rows,
                ),
            ]
            single_results_container.visible = True
            single_status_text.value = "✔ تحلیل با موفقیت انجام شد."
            single_status_text.color = ft.Colors.GREEN_700
        except Exception as ex:
            single_status_text.value = f"❌ خطا: {str(ex)}"
            single_status_text.color = ft.Colors.RED_600
        finally:
            single_progress_ring.visible = False
            btn_run_single_ref["disabled"] = False
            btn_run_single_container.bgcolor = ft.Colors.TEAL_600
            page.update()

    # تاریخچه تک تصویر
    single_hist_col = ft.Column(spacing=6, scroll=ft.ScrollMode.AUTO, height=280)

    def load_single_history():
        single_hist_col.controls.clear()
        if not os.path.exists(json_log_path):
            single_hist_col.controls.append(ft.Text("سابقه تحلیلی یافت نشد.", size=12))
            return
        try:
            with open(json_log_path, "r", encoding="utf-8") as f:
                logs = json.load(f)
            if not logs:
                single_hist_col.controls.append(ft.Text("آرشیو خالی است.", size=12))
                return
            for idx, item in enumerate(logs):
                t_str = item.get("timestamp", "")
                img_n = item.get("image_name", "")
                tot = item.get("total_colonies", 0)
                b64 = item.get("annotated_image", "")

                def make_restore(b):
                    def _r(e):
                        single_img_preview.src = f"data:image/jpeg;base64,{b}"
                        single_image_viewer.visible = True
                        single_hist_panel.visible = False
                        page.update()

                    return _r

                def make_del(i):
                    def _d(e):
                        logs.pop(i)
                        with open(json_log_path, "w", encoding="utf-8") as fw:
                            json.dump(logs, fw, ensure_ascii=False)
                        load_single_history()
                        page.update()

                    return _d

                card = ft.Container(
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Row(
                                [
                                    ft.Container(
                                        content=ft.Image(
                                            src=(
                                                f"data:image/jpeg;base64,{b64}"
                                                if b64
                                                else ""
                                            ),
                                            width=45,
                                            height=45,
                                            fit="cover",
                                            border_radius=4,
                                        ),
                                        width=45,
                                        height=45,
                                        border_radius=4,
                                        bgcolor=ft.Colors.GREY_800,
                                    ),
                                    ft.Column(
                                        [
                                            ft.Text(
                                                img_n,
                                                size=11,
                                                weight=ft.FontWeight.BOLD,
                                            ),
                                            ft.Text(
                                                f"{tot} کلنی | {t_str}",
                                                size=10,
                                                color=ft.Colors.GREY_600,
                                            ),
                                        ],
                                        spacing=2,
                                    ),
                                ],
                                spacing=6,
                            ),
                            ft.Row(
                                [
                                    ft.IconButton(
                                        ft.Icons.VISIBILITY,
                                        icon_size=16,
                                        icon_color=ft.Colors.TEAL_600,
                                        on_click=make_restore(b64),
                                    ),
                                    ft.IconButton(
                                        ft.Icons.DELETE_OUTLINE,
                                        icon_size=16,
                                        icon_color=ft.Colors.RED_400,
                                        on_click=make_del(idx),
                                    ),
                                ],
                                spacing=0,
                            ),
                        ],
                    ),
                    padding=6,
                    border_radius=6,
                    bgcolor=ft.Colors.GREY_100 if not is_dark else ft.Colors.GREY_900,
                )
                single_hist_col.controls.append(card)
        except Exception as ex:
            single_hist_col.controls.append(ft.Text(f"خطا: {ex}", color=ft.Colors.RED))

    single_hist_panel = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Text(
                            "آرشیو تحلیل‌های تک‌تصویر",
                            weight=ft.FontWeight.BOLD,
                            size=12,
                        ),
                        ft.IconButton(
                            ft.Icons.CLOSE,
                            icon_size=16,
                            on_click=lambda e: setattr(
                                single_hist_panel, "visible", False
                            )
                            or page.update(),
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                single_hist_col,
            ],
            spacing=6,
        ),
        padding=8,
        border_radius=8,
        bgcolor=ft.Colors.BLUE_GREY_50 if not is_dark else ft.Colors.GREY_800,
        visible=False,
    )

    btn_run_single_container = ft.Container(
        content=ft.Row(
            [
                ft.Icon(ft.Icons.AUTO_AWESOME, color=ft.Colors.WHITE, size=15),
                ft.Text(
                    "تحلیل هوشمند",
                    color=ft.Colors.WHITE,
                    size=11,
                    weight=ft.FontWeight.BOLD,
                ),
            ],
            spacing=4,
        ),
        bgcolor=ft.Colors.GREY_400,
        border_radius=6,
        padding=8,
        ink=True,
        on_click=single_process_ai,
    )

    single_view_content = ft.Column(
        spacing=8,
        controls=[
            ft.Row(
                spacing=6,
                controls=[
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Icon(
                                    ft.Icons.ADD_A_PHOTO, color=ft.Colors.WHITE, size=15
                                ),
                                ft.Text(
                                    "انتخاب پلیت",
                                    color=ft.Colors.WHITE,
                                    size=11,
                                    weight=ft.FontWeight.BOLD,
                                ),
                            ],
                            spacing=4,
                        ),
                        bgcolor=ft.Colors.BLUE_600,
                        border_radius=6,
                        padding=8,
                        ink=True,
                        on_click=single_pick_image,
                    ),
                    btn_run_single_container,
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Icon(
                                    ft.Icons.HISTORY, color=ft.Colors.WHITE, size=15
                                ),
                                ft.Text(
                                    "سوابق",
                                    color=ft.Colors.WHITE,
                                    size=11,
                                    weight=ft.FontWeight.BOLD,
                                ),
                            ],
                            spacing=4,
                        ),
                        bgcolor=ft.Colors.INDIGO_600,
                        border_radius=6,
                        padding=8,
                        ink=True,
                        on_click=lambda e: setattr(
                            single_hist_panel, "visible", not single_hist_panel.visible
                        )
                        or (
                            load_single_history() if single_hist_panel.visible else None
                        )
                        or page.update(),
                    ),
                    single_progress_ring,
                ],
            ),
            single_status_text,
            single_hist_panel,
            single_image_viewer,
            single_results_container,
        ],
    )

    # ==========================================================
    #           بخش ۲: پایش رشد زمانی (Time-Series Tracker)
    # ==========================================================
    ts_project_name_input = ft.TextField(
        label="نام روند زمانی / پروژه پایش",
        hint_text="مثال: بررسی رشد E.coli بر روی آگار مغذی",
        dense=True,
        text_size=12,
        color=ui_text,
        label_style=ft.TextStyle(color=ui_label, size=11),
        cursor_color=ui_focused_border,
        border_color=ui_border,
        focused_border_color=ui_focused_border,
        bgcolor=ui_field_bg,
        expand=True,
    )
    ts_stages_count_input = ft.TextField(
        label="تعداد بازه‌ها (استیج)",
        value="2",
        dense=True,
        text_size=12,
        color=ui_text,
        label_style=ft.TextStyle(color=ui_label, size=11),
        cursor_color=ui_focused_border,
        border_color=ui_border,
        focused_border_color=ui_focused_border,
        bgcolor=ui_field_bg,
        width=110,
        keyboard_type=ft.KeyboardType.NUMBER,
    )

    ts_stages_data = []  # لیستی از دیکشنری‌های استیج
    ts_stages_column = ft.Column(spacing=10)
    ts_status_text = ft.Text(
        "برای شروع، نام پروژه و تعداد استیج‌ها را مشخص کرده و دکمه را بزنید.",
        size=12,
        color=ft.Colors.GREY_700,
    )
    ts_progress_ring = ft.ProgressRing(
        visible=False, width=22, height=22, stroke_width=3
    )
    ts_analysis_results_col = ft.Column(spacing=8, visible=False)

    def generate_stage_card(stage_idx, initial_data=None):
        data = initial_data or {
            "title": f"استیج {stage_idx + 1}",
            "time": datetime.now().strftime("%Y/%m/%d - %H:%M"),
            "desc": "",
            "img_path": None,
            "img_b64": None,
            "analysis": None,
        }
        if len(ts_stages_data) <= stage_idx:
            ts_stages_data.append(data)
        else:
            ts_stages_data[stage_idx] = data

        title_field = ft.TextField(
            label="عنوان استیج",
            value=data["title"],
            dense=True,
            text_size=11,
            color=ui_text,
            label_style=ft.TextStyle(color=ui_label, size=10),
            cursor_color=ui_focused_border,
            border_color=ui_border,
            focused_border_color=ui_focused_border,
            bgcolor=ui_field_bg,
            expand=True,
        )
        time_field = ft.TextField(
            label="تاریخ و ساعت ثبت",
            value=data["time"],
            dense=True,
            text_size=11,
            color=ui_text,
            label_style=ft.TextStyle(color=ui_label, size=10),
            cursor_color=ui_focused_border,
            border_color=ui_border,
            focused_border_color=ui_focused_border,
            bgcolor=ui_field_bg,
            width=160,
        )
        desc_field = ft.TextField(
            label="توضیحات و شرایط نگهداری (دما، رطوبت و...)",
            value=data["desc"],
            dense=True,
            text_size=11,
            color=ui_text,
            label_style=ft.TextStyle(color=ui_label, size=10),
            cursor_color=ui_focused_border,
            border_color=ui_border,
            focused_border_color=ui_focused_border,
            bgcolor=ui_field_bg,
            multiline=True,
            min_lines=1,
            max_lines=3,
        )

        thumb_img = ft.Image(
            src=(
                f"data:image/jpeg;base64,{data['img_b64']}"
                if data.get("img_b64")
                else ""
            ),
            width=80,
            height=80,
            fit="cover",
            border_radius=6,
            visible=bool(data.get("img_b64")),
        )
        thumb_placeholder = ft.Container(
            content=ft.Icon(
                ft.Icons.ADD_PHOTO_ALTERNATE,
                size=24,
                color=ft.Colors.GREY_300 if is_dark else ft.Colors.GREY_700,
            ),
            width=80,
            height=80,
            bgcolor=ft.Colors.GREY_800 if is_dark else ft.Colors.GREY_200,
            border=ft.Border.all(1, ui_card_border),
            border_radius=6,
            alignment=ft.Alignment(0, 0),
            visible=not bool(data.get("img_b64")),
        )

        async def pick_stage_img(e):
            try:
                files = await file_picker.pick_files(
                    dialog_title=f"انتخاب تصویر پلیت برای {title_field.value}",
                    allowed_extensions=["jpg", "jpeg", "png", "bmp", "webp"],
                    allow_multiple=False,
                )
                if files and len(files) > 0:
                    p = files[0].path
                    data["img_path"] = p
                    with open(p, "rb") as f:
                        b64_str = base64.b64encode(f.read()).decode("utf-8")
                    data["img_b64"] = b64_str
                    thumb_img.src = f"data:image/jpeg;base64,{b64_str}"
                    thumb_img.visible = True
                    thumb_placeholder.visible = False
                    ts_status_text.value = f"تصویر {title_field.value} ثبت شد."
                    ts_status_text.color = ft.Colors.GREEN_700
                    page.update()
            except Exception as ex:
                ts_status_text.value = f"خطا در دریافت تصویر: {ex}"
                ts_status_text.color = ft.Colors.RED_600
                page.update()

        def sync_fields(e):
            data["title"] = title_field.value
            data["time"] = time_field.value
            data["desc"] = desc_field.value
            stage_header_title.value = title_field.value or f"استیج {stage_idx + 1}"

        stage_header_title = ft.Text(
            data["title"], weight=ft.FontWeight.BOLD, size=11, color=ui_text
        )
        title_field.on_change = sync_fields
        time_field.on_change = sync_fields
        desc_field.on_change = sync_fields

        def remove_stage(e):
            if len(ts_stages_data) > stage_idx:
                ts_stages_data.pop(stage_idx)
            rebuild_stage_cards()
            page.update()

        card = ft.Container(
            content=ft.Column(
                spacing=4,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Row(
                                [
                                    ft.Container(
                                        content=ft.Text(
                                            f"گام {stage_idx + 1}",
                                            size=11,
                                            color=ft.Colors.WHITE,
                                            weight=ft.FontWeight.BOLD,
                                        ),
                                        bgcolor=ft.Colors.TEAL_700,
                                        padding=4,
                                        border_radius=4,
                                    ),
                                    ft.Text(
                                        data["title"],
                                        weight=ft.FontWeight.BOLD,
                                        size=12,
                                    ),
                                ],
                                spacing=6,
                            ),
                            ft.IconButton(
                                ft.Icons.DELETE_OUTLINE,
                                icon_size=18,
                                icon_color=ft.Colors.RED_400,
                                tooltip="حذف این استیج",
                                on_click=remove_stage,
                            ),
                        ],
                    ),
                    ft.Row(
                        alignment=ft.MainAxisAlignment.START,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                        controls=[
                            ft.Container(
                                content=ft.Stack([thumb_placeholder, thumb_img]),
                                ink=True,
                                on_click=pick_stage_img,
                                tooltip="کلیک برای انتخاب/تغییر تصویر",
                            ),
                            ft.Column(
                                spacing=4,
                                expand=True,
                                controls=[
                                    ft.Row([title_field, time_field], spacing=6),
                                    desc_field,
                                ],
                            ),
                        ],
                        spacing=8,
                    ),
                ],
            ),
            padding=8,
            border_radius=8,
            bgcolor=ui_card_bg,
            border=ft.Border.all(1, ui_card_border),
        )
        return card

    def rebuild_stage_cards():
        ts_stages_column.controls.clear()
        for idx, item in enumerate(ts_stages_data):
            ts_stages_column.controls.append(generate_stage_card(idx, item))

    def setup_new_time_series(e):
        name = ts_project_name_input.value.strip() or "روند زمانی جدید"
        try:
            cnt = int(ts_stages_count_input.value or "2")
            cnt = max(2, min(cnt, 10))
        except Exception:
            cnt = 2

        ts_stages_data.clear()
        for i in range(cnt):
            ts_stages_data.append(
                {
                    "title": f"استیج {i + 1}",
                    "time": datetime.now().strftime("%Y/%m/%d - %H:%M"),
                    "desc": "",
                    "img_path": None,
                    "img_b64": None,
                    "analysis": None,
                }
            )
        rebuild_stage_cards()
        ts_analysis_results_col.visible = False
        ts_status_text.value = f"روند «{name}» با {cnt} استیج آماده ورود تصاویر است."
        ts_status_text.color = ft.Colors.GREEN_700
        page.update()

    def add_single_stage(e):
        idx = len(ts_stages_data)
        ts_stages_data.append(
            {
                "title": f"استیج {idx + 1}",
                "time": datetime.now().strftime("%Y/%m/%d - %H:%M"),
                "desc": "",
                "img_path": None,
                "img_b64": None,
                "analysis": None,
            }
        )
        rebuild_stage_cards()
        ts_status_text.value = f"استیج {idx + 1} اضافه شد."
        page.update()

    # ------------------ تحلیل مقایسه‌ای پیش‌رونده ------------------
    async def run_timeseries_analysis(e):
        if len(ts_stages_data) < 2:
            ts_status_text.value = "حداقل به ۲ استیج برای تحلیل رشد و مقایسه نیاز است."
            ts_status_text.color = ft.Colors.RED_600
            page.update()
            return

        missing = [i + 1 for i, s in enumerate(ts_stages_data) if not s.get("img_b64")]
        if missing:
            ts_status_text.value = f"تصویر استیج‌های زیر بارگذاری نشده است: {missing}"
            ts_status_text.color = ft.Colors.RED_600
            page.update()
            return

        ts_progress_ring.visible = True
        ts_status_text.value = (
            "⏳ هوش مصنوعی در حال تحلیل و مقایسه پیش‌رونده استیج‌ها..."
        )
        ts_status_text.color = ft.Colors.BLUE_600
        page.update()

        try:
            # ۱. تحلیل جداگانه هر استیج
            for s in ts_stages_data:
                # تبدیل base64 به فایل موقت یا استفاده از img_path
                temp_p = s.get("img_path")
                if not temp_p or not os.path.exists(temp_p):
                    temp_p = str(user_data_dir / f"temp_{os.urandom(4).hex()}.jpg")
                    with open(temp_p, "wb") as f:
                        f.write(base64.b64decode(s["img_b64"]))

                total, avg_sz, cur_t, cls_cnt, conf_sum, ann_b64 = (
                    await asyncio.to_thread(run_yolo_inference, temp_p)
                )
                s["analysis"] = {
                    "total": total,
                    "avg_size": avg_sz,
                    "classes": cls_cnt,
                    "annotated_b64": ann_b64,
                }

            # نمودار دو‌محوره: ستون تعداد کلنی و خط میانگین مساحت
            chart_labels = [
                shape_chart_text(
                    s.get("title") or f"Stage {i + 1}", fallback=f"Stage {i + 1}"
                )
                for i, s in enumerate(ts_stages_data)
            ]
            count_axis_label = shape_chart_text("Colony Count")
            time_axis_label = shape_chart_text("Stage / Time")
            size_axis_label = shape_chart_text("Average Size / px²")
            count_legend_label = shape_chart_text("Colony Count")
            size_legend_label = shape_chart_text("Average Size / px²")
            colony_counts = [s["analysis"]["total"] for s in ts_stages_data]
            average_sizes = [s["analysis"]["avg_size"] for s in ts_stages_data]
            chart_bg = "#202124" if is_dark else "#ffffff"
            chart_fg = "#f1f3f4" if is_dark else "#202124"
            fig, ax_count = plt.subplots(figsize=(9, 4.5), dpi=140)
            fig.patch.set_facecolor(chart_bg)
            ax_count.set_facecolor(chart_bg)
            x_positions = np.arange(len(chart_labels))
            bars = ax_count.bar(
                x_positions,
                colony_counts,
                width=0.58,
                color="#26a69a",
                alpha=0.88,
                label=count_legend_label,
            )
            ax_count.set_ylabel(count_axis_label, color=chart_fg, fontsize=10)
            ax_count.set_xlabel(time_axis_label, color=chart_fg, fontsize=10)
            ax_count.set_xticks(x_positions)
            ax_count.set_xticklabels(
                chart_labels, rotation=20, ha="right", color=chart_fg, fontsize=8
            )
            ax_count.tick_params(axis="y", colors=chart_fg, labelsize=8)
            ax_count.grid(axis="y", linestyle="--", alpha=0.28, color=chart_fg)
            ax_size = ax_count.twinx()
            (line,) = ax_size.plot(
                x_positions,
                average_sizes,
                color="#ffb74d",
                marker="o",
                linewidth=2.2,
                markersize=6,
                label=size_legend_label,
            )
            ax_size.set_ylabel(size_axis_label, color=chart_fg, fontsize=10)
            ax_size.tick_params(axis="y", colors=chart_fg, labelsize=8)
            for spine in list(ax_count.spines.values()) + list(ax_size.spines.values()):
                spine.set_color("#667085" if is_dark else "#9aa0a6")
            ax_count.legend(
                [bars, line],
                [count_legend_label, size_legend_label],
                loc="upper left",
                frameon=True,
                fontsize=8,
                facecolor=chart_bg,
                edgecolor="#667085",
                labelcolor=chart_fg,
            )
            fig.tight_layout()
            chart_buffer = io.BytesIO()
            fig.savefig(
                chart_buffer, format="png", facecolor=chart_bg, bbox_inches="tight"
            )
            plt.close(fig)
            current_chart_png_bytes["data"] = chart_buffer.getvalue()
            chart_b64 = base64.b64encode(current_chart_png_bytes["data"]).decode(
                "ascii"
            )

            # ۲. مقایسه گام‌به‌گام استیج‌ها
            comparison_cards = []
            report_lines = [
                "============================================================",
                f"گزارش تخصصی پایش رشد زمانی: {ts_project_name_input.value.strip() or 'پروژه کشت'}",
                f"تاریخ تولید گزارش: {datetime.now().strftime('%Y/%m/%d - %H:%M')}",
                "============================================================\n",
            ]

            for i in range(len(ts_stages_data)):
                cur = ts_stages_data[i]
                cur_an = cur["analysis"]
                report_lines.append(f"--- {cur['title']} ({cur['time']}) ---")
                report_lines.append(f"توضیحات: {cur.get('desc', 'ندارد')}")
                report_lines.append(
                    f"مجموع کلنی‌ها: {cur_an['total']} | میانگین مساحت: ~{cur_an['avg_size']} px²"
                )
                report_lines.append(f"تفکیک گونه‌ها: {cur_an['classes']}\n")

                if i > 0:
                    prev = ts_stages_data[i - 1]
                    prev_an = prev["analysis"]

                    d_count = cur_an["total"] - prev_an["total"]
                    pct_count = (
                        ((d_count / prev_an["total"]) * 100)
                        if prev_an["total"]
                        else (100.0 if d_count > 0 else 0.0)
                    )
                    d_size = cur_an["avg_size"] - prev_an["avg_size"]
                    pct_size = (
                        ((d_size / prev_an["avg_size"]) * 100)
                        if prev_an["avg_size"]
                        else (100.0 if d_size > 0 else 0.0)
                    )
                    prev_biomass = prev_an["total"] * prev_an["avg_size"]
                    cur_biomass = cur_an["total"] * cur_an["avg_size"]
                    d_biomass = cur_biomass - prev_biomass
                    pct_biomass = (
                        ((d_biomass / prev_biomass) * 100)
                        if prev_biomass
                        else (100.0 if d_biomass > 0 else 0.0)
                    )
                    growth_rate = float(d_count)  # colonies per adjacent-stage interval

                    # تشخیص مرحله رشد بر اساس جهت تغییر تعداد و شاخص تقریبی بیومس
                    if d_count > 0 and d_biomass > 0 and pct_count >= 20:
                        phase_comment = "رشد فعال و محتملِ فاز لگاریتمی: افزایش محسوس تعداد کلنی‌ها همراه با افزایش بیومس؛ روند تکثیر غالب است."
                    elif d_count > 0 and d_biomass > 0:
                        phase_comment = "رشد پیشرونده: تعداد کلنی و بیومس افزایش یافته‌اند، اما شدت تغییر متوسط است؛ پایش در فاصله زمانی بعدی توصیه می‌شود."
                    elif d_count == 0 and d_biomass > 0:
                        phase_comment = "فاز بلوغ/بزرگ‌شدن: شمار کلنی ثابت مانده اما بیومس تخمینی افزایش دارد؛ گسترش اندازه محتمل است."
                    elif d_count < 0 and d_biomass > 0:
                        phase_comment = "الگوی ترکیبی: تعداد کلنی کاهش یافته ولی بیومس کلی بالاتر است؛ ادغام کلنی‌ها یا رشد اندازه‌ای را بررسی کنید."
                    elif d_count < 0 and d_biomass <= 0:
                        phase_comment = "افت جمعیت و بیومس: سازگار با فاز مرگ، مهار رشد یا تفاوت شرایط تصویربرداری؛ شرایط کشت و کیفیت تصویر را بررسی کنید."
                    elif d_count == 0 and d_biomass == 0:
                        phase_comment = "سکون نسبی: تعداد و بیومس تخمینی تغییر نکرده‌اند؛ با داده‌های فعلی رشد قابل تشخیصی دیده نمی‌شود."
                    else:
                        phase_comment = "تغییرات نامتوازن در تعداد و بیومس: احتمال تغییر شکل/اندازه کلنی یا خطای تصویربرداری را با نمونه‌های بعدی ارزیابی کنید."

                    comp_card = ft.Container(
                        content=ft.Column(
                            spacing=4,
                            controls=[
                                ft.Row(
                                    [
                                        ft.Icon(
                                            ft.Icons.TRENDING_UP,
                                            color=ft.Colors.TEAL_600,
                                            size=18,
                                        ),
                                        ft.Text(
                                            f"مقایسه: {prev['title']}  ⬅  {cur['title']}",
                                            weight=ft.FontWeight.BOLD,
                                            size=12,
                                        ),
                                    ],
                                    spacing=4,
                                ),
                                ft.Row(
                                    [
                                        ft.Text(
                                            f"تغییر تعداد: {'+' if d_count >= 0 else ''}{d_count} ({round(pct_count, 1)}%)",
                                            size=11,
                                            color=(
                                                ft.Colors.GREEN_700
                                                if d_count >= 0
                                                else ft.Colors.RED_600
                                            ),
                                            weight=ft.FontWeight.BOLD,
                                        ),
                                        ft.Text(
                                            f"تغییر میانگین اندازه: {'+' if d_size >= 0 else ''}{d_size} px²",
                                            size=11,
                                            color=ft.Colors.BLUE_700,
                                        ),
                                    ],
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                ),
                                ft.Text(
                                    f"نرخ تغییر شمار: {growth_rate:+.1f} کلنی/بازه | تغییر میانگین اندازه: {pct_size:+.1f}%",
                                    size=11,
                                    color=(
                                        ft.Colors.BLUE_300
                                        if is_dark
                                        else ft.Colors.BLUE_800
                                    ),
                                ),
                                ft.Text(
                                    f"بیومس تخمینی (تعداد × میانگین مساحت): {prev_biomass:,} → {cur_biomass:,} px² | تغییر: {d_biomass:+,} px² ({pct_biomass:+.1f}%)",
                                    size=11,
                                    color=(
                                        ft.Colors.AMBER_200
                                        if is_dark
                                        else ft.Colors.BROWN_800
                                    ),
                                ),
                                ft.Text(
                                    f"💡 تشخیص فاز: {phase_comment}",
                                    size=11,
                                    color=(
                                        ft.Colors.INDIGO_100
                                        if is_dark
                                        else ft.Colors.INDIGO_900
                                    ),
                                ),
                            ],
                        ),
                        padding=8,
                        border_radius=8,
                        bgcolor=(
                            ft.Colors.BLUE_GREY_50
                            if not is_dark
                            else ft.Colors.GREY_800
                        ),
                        border=ft.Border.all(1, ui_card_border),
                    )
                    comparison_cards.append(comp_card)

                    report_lines.append(f">> مقایسه با {prev['title']}:")
                    report_lines.append(
                        f"   اختلاف تعداد کلنی: {'+' if d_count >= 0 else ''}{d_count} ({round(pct_count, 1)}%)"
                    )
                    report_lines.append(
                        f"   تغییر میانگین مساحت: {d_size:+} px² ({pct_size:+.1f}%)"
                    )
                    report_lines.append(
                        f"   نرخ تغییر شمار: {growth_rate:+.1f} کلنی/بازه"
                    )
                    report_lines.append(
                        f"   بیومس تخمینی: {prev_biomass:,} → {cur_biomass:,} px²؛ تغییر {d_biomass:+,} px² ({pct_biomass:+.1f}%)"
                    )
                    report_lines.append(f"   تشخیص فاز: {phase_comment}\n")

            current_report_text["text"] = "\n".join(report_lines)

            # ۳. ذخیره خودکار پروژه در تاریخچه سری‌های زمانی
            proj_record = {
                "id": datetime.now().strftime("%Y%m%d_%H%M%S"),
                "name": ts_project_name_input.value.strip() or "روند زمانی بی نام",
                "last_updated": datetime.now().strftime("%Y/%m/%d - %H:%M"),
                "stages": ts_stages_data,
                "report": current_report_text["text"],
            }

            try:
                ts_logs = []
                if os.path.exists(ts_json_log_path):
                    with open(ts_json_log_path, "r", encoding="utf-8") as f:
                        ts_logs = json.load(f)
                # جایگزینی اگر پروژه‌ای با همین نام بود یا اضافه شدن
                existing_idx = next(
                    (
                        i
                        for i, p in enumerate(ts_logs)
                        if p.get("name") == proj_record["name"]
                    ),
                    -1,
                )
                if existing_idx >= 0:
                    ts_logs[existing_idx] = proj_record
                else:
                    ts_logs.insert(0, proj_record)

                with open(ts_json_log_path, "w", encoding="utf-8") as f:
                    json.dump(ts_logs, f, ensure_ascii=False)
            except Exception as e_log:
                print(f"Time-series save error: {e_log}")

            # ۴. نمایش نتایج در رابط کاربری
            ts_analysis_results_col.controls = [
                ft.Divider(height=10),
                ft.Row(
                    [
                        ft.Text(
                            "📊 نتایج و تحلیل مقایسه‌ای روند زمانی",
                            weight=ft.FontWeight.BOLD,
                            size=13,
                            color=(
                                ft.Colors.TEAL_800
                                if not is_dark
                                else ft.Colors.TEAL_200
                            ),
                        ),
                        ft.Container(
                            content=ft.Row(
                                [
                                    ft.Icon(
                                        ft.Icons.DOWNLOAD,
                                        size=14,
                                        color=ft.Colors.WHITE,
                                    ),
                                    ft.Text(
                                        "دانلود گزارش متنی (TXT)",
                                        size=11,
                                        color=ft.Colors.WHITE,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                ],
                                spacing=4,
                            ),
                            bgcolor=ft.Colors.INDIGO_600,
                            padding=6,
                            border_radius=6,
                            ink=True,
                            on_click=download_report_clicked,
                        ),
                        ft.Container(
                            content=ft.Row(
                                [
                                    ft.Icon(
                                        ft.Icons.DOWNLOAD,
                                        size=14,
                                        color=ft.Colors.WHITE,
                                    ),
                                    ft.Text(
                                        "دانلود نمودار (PNG)",
                                        size=11,
                                        color=ft.Colors.WHITE,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                ],
                                spacing=4,
                            ),
                            bgcolor=ft.Colors.TEAL_700,
                            padding=6,
                            border_radius=6,
                            ink=True,
                            on_click=download_chart_png_clicked,
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                ft.Container(
                    content=ft.Image(
                        src=f"data:image/png;base64,{chart_b64}",
                        fit="contain",
                        height=320,
                        expand=True,
                    ),
                    padding=8,
                    border_radius=8,
                    bgcolor=ui_card_bg,
                    border=ft.Border.all(1, ui_card_border),
                ),
                ft.Column(controls=comparison_cards, spacing=6),
            ]
            ts_analysis_results_col.visible = True
            ts_status_text.value = (
                "✔ تحلیل مقایسه‌ای انجام شد و در آرشیو روندها ذخیره گردید."
            )
            ts_status_text.color = ft.Colors.GREEN_700

        except Exception as ex:
            ts_status_text.value = f"❌ خطا در تحلیل مقایسه‌ای: {str(ex)}"
            ts_status_text.color = ft.Colors.RED_600
        finally:
            ts_progress_ring.visible = False
            page.update()

    async def download_chart_png_clicked(e):
        png_data = current_chart_png_bytes.get("data")
        if not png_data:
            ts_status_text.value = (
                "ابتدا تحلیل سری زمانی را اجرا کنید تا نمودار آماده شود."
            )
            ts_status_text.color = ft.Colors.RED_600
            page.update()
            return
        try:
            def_name = f"growth_chart_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            await save_chart_picker.save_file(
                dialog_title="ذخیره نمودار پایش رشد به صورت PNG",
                file_name=def_name,
                src_bytes=png_data,
            )
        except Exception as ex:
            ts_status_text.value = f"خطا در ذخیره نمودار PNG: {ex}"
            ts_status_text.color = ft.Colors.RED_600
            page.update()

    async def download_report_clicked(e):
        if not current_report_text["text"]:
            return
        try:
            r_bytes = current_report_text["text"].encode("utf-8")
            def_name = f"growth_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
            await save_report_picker.save_file(
                dialog_title="ذخیره گزارش متنی پایش رشد",
                file_name=def_name,
                src_bytes=r_bytes,
            )
        except Exception as ex:
            ts_status_text.value = f"خطا در دانلود گزارش: {ex}"
            page.update()

    # ------------------ پنل آرشیو پروژه‌های زمانی با جست‌وجوی آنی ------------------
    ts_search_field = ft.TextField(
        label="جست‌وجوی پروژه...",
        prefix_icon=ft.Icons.SEARCH,
        dense=True,
        text_size=11,
        color=ui_text,
        label_style=ft.TextStyle(color=ui_label, size=10),
        cursor_color=ui_focused_border,
        border_color=ui_border,
        focused_border_color=ui_focused_border,
        bgcolor=ui_field_bg,
        expand=True,
    )
    ts_history_list_col = ft.Column(spacing=6, scroll=ft.ScrollMode.AUTO, height=280)

    def load_timeseries_history(filter_query=""):
        ts_history_list_col.controls.clear()
        if not os.path.exists(ts_json_log_path):
            ts_history_list_col.controls.append(
                ft.Text("هنوز پروژه‌ای ثبت نشده است.", size=11)
            )
            return
        try:
            with open(ts_json_log_path, "r", encoding="utf-8") as f:
                ts_logs = json.load(f)

            filtered = [
                p for p in ts_logs if filter_query.lower() in p.get("name", "").lower()
            ]
            if not filtered:
                ts_history_list_col.controls.append(ft.Text("موردی یافت نشد.", size=11))
                return

            for idx, proj in enumerate(filtered):
                p_name = proj.get("name", "بی‌نام")
                p_time = proj.get("last_updated", "")
                stg_cnt = len(proj.get("stages", []))

                def make_restore_proj(target_proj):
                    def _res(e):
                        ts_project_name_input.value = target_proj.get("name", "")
                        ts_stages_data.clear()
                        for stg in target_proj.get("stages", []):
                            ts_stages_data.append(stg)
                        ts_stages_count_input.value = str(len(ts_stages_data))
                        rebuild_stage_cards()
                        current_report_text["text"] = target_proj.get("report", "")
                        ts_history_panel.visible = False
                        ts_status_text.value = f"پروژه «{p_name}» بارگذاری شد. می‌توانید استیج جدید اضافه کنید."
                        ts_status_text.color = ft.Colors.GREEN_700
                        page.update()

                    return _res

                def make_delete_proj(target_name):
                    def _del(e):
                        with open(ts_json_log_path, "r", encoding="utf-8") as fr:
                            all_p = json.load(fr)
                        new_all = [p for p in all_p if p.get("name") != target_name]
                        with open(ts_json_log_path, "w", encoding="utf-8") as fw:
                            json.dump(new_all, fw, ensure_ascii=False)
                        load_timeseries_history(ts_search_field.value)
                        page.update()

                    return _del

                p_card = ft.Container(
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Column(
                                [
                                    ft.Text(
                                        f"🔬 {p_name}",
                                        size=11,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Text(
                                        f"دارای {stg_cnt} استیج | آخرین ویرایش: {p_time}",
                                        size=10,
                                        color=ft.Colors.GREY_600,
                                    ),
                                ],
                                spacing=2,
                            ),
                            ft.Row(
                                [
                                    ft.IconButton(
                                        ft.Icons.FOLDER_OPEN,
                                        tooltip="بارگذاری و ادامه",
                                        icon_size=18,
                                        icon_color=ft.Colors.TEAL_600,
                                        on_click=make_restore_proj(proj),
                                    ),
                                    ft.IconButton(
                                        ft.Icons.DELETE_OUTLINE,
                                        tooltip="حذف پروژه",
                                        icon_size=18,
                                        icon_color=ft.Colors.RED_400,
                                        on_click=make_delete_proj(p_name),
                                    ),
                                ],
                                spacing=0,
                            ),
                        ],
                    ),
                    padding=6,
                    border_radius=6,
                    bgcolor=ft.Colors.GREY_900 if is_dark else ft.Colors.GREY_100,
                    border=ft.Border.all(1, ui_card_border),
                )
                ts_history_list_col.controls.append(p_card)
        except Exception as ex:
            ts_history_list_col.controls.append(
                ft.Text(f"خطا در خواندن: {ex}", color=ft.Colors.RED)
            )

    ts_search_field.on_change = lambda e: (
        load_timeseries_history(ts_search_field.value),
        page.update(),
    )

    ts_history_panel = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Text(
                            "آرشیو پروژه‌های زمانی", weight=ft.FontWeight.BOLD, size=12
                        ),
                        ft.IconButton(
                            ft.Icons.CLOSE,
                            icon_size=16,
                            on_click=lambda e: setattr(
                                ts_history_panel, "visible", False
                            )
                            or page.update(),
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                ts_search_field,
                ts_history_list_col,
            ],
            spacing=6,
        ),
        padding=8,
        border_radius=8,
        bgcolor=ft.Colors.BLUE_GREY_50 if not is_dark else ft.Colors.GREY_800,
        visible=False,
    )

    timeseries_view_content = ft.Column(
        spacing=8,
        visible=False,
        controls=[
            ft.Container(
                content=ft.Column(
                    [
                        ft.Row(
                            [ts_project_name_input, ts_stages_count_input], spacing=6
                        ),
                        ft.Row(
                            [
                                ft.Container(
                                    content=ft.Row(
                                        [
                                            ft.Icon(
                                                ft.Icons.PLAY_ARROW,
                                                color=ft.Colors.WHITE,
                                                size=15,
                                            ),
                                            ft.Text(
                                                "ایجاد / تنظیم ساختار",
                                                color=ft.Colors.WHITE,
                                                size=11,
                                                weight=ft.FontWeight.BOLD,
                                            ),
                                        ],
                                        spacing=4,
                                    ),
                                    bgcolor=ft.Colors.TEAL_600,
                                    padding=8,
                                    border_radius=6,
                                    ink=True,
                                    on_click=setup_new_time_series,
                                ),
                                ft.Container(
                                    content=ft.Row(
                                        [
                                            ft.Icon(
                                                ft.Icons.ADD,
                                                color=ft.Colors.WHITE,
                                                size=15,
                                            ),
                                            ft.Text(
                                                "افزودن استیج جدید",
                                                color=ft.Colors.WHITE,
                                                size=11,
                                                weight=ft.FontWeight.BOLD,
                                            ),
                                        ],
                                        spacing=4,
                                    ),
                                    bgcolor=ft.Colors.BLUE_GREY_600,
                                    padding=8,
                                    border_radius=6,
                                    ink=True,
                                    on_click=add_single_stage,
                                ),
                                ft.Container(
                                    content=ft.Row(
                                        [
                                            ft.Icon(
                                                ft.Icons.FOLDER,
                                                color=ft.Colors.WHITE,
                                                size=15,
                                            ),
                                            ft.Text(
                                                "آرشیو پروژه‌ها",
                                                color=ft.Colors.WHITE,
                                                size=11,
                                                weight=ft.FontWeight.BOLD,
                                            ),
                                        ],
                                        spacing=4,
                                    ),
                                    bgcolor=ft.Colors.INDIGO_600,
                                    padding=8,
                                    border_radius=6,
                                    ink=True,
                                    on_click=lambda e: setattr(
                                        ts_history_panel,
                                        "visible",
                                        not ts_history_panel.visible,
                                    )
                                    or (
                                        load_timeseries_history()
                                        if ts_history_panel.visible
                                        else None
                                    )
                                    or page.update(),
                                ),
                            ],
                            spacing=6,
                        ),
                    ],
                    spacing=6,
                ),
                padding=8,
                border_radius=8,
                bgcolor=ft.Colors.GREY_900 if is_dark else ft.Colors.BLUE_GREY_50,
                border=ft.Border.all(1, ui_card_border),
            ),
            ts_status_text,
            ts_history_panel,
            ts_stages_column,
            ft.Row(
                [
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Icon(
                                    ft.Icons.COMPARE, color=ft.Colors.WHITE, size=16
                                ),
                                ft.Text(
                                    "تحلیل مقایسه‌ای رشد هوش مصنوعی",
                                    color=ft.Colors.WHITE,
                                    size=12,
                                    weight=ft.FontWeight.BOLD,
                                ),
                            ],
                            spacing=6,
                        ),
                        bgcolor=ft.Colors.TEAL_700,
                        padding=10,
                        border_radius=6,
                        ink=True,
                        on_click=run_timeseries_analysis,
                    ),
                    ts_progress_ring,
                ],
                spacing=8,
            ),
            ts_analysis_results_col,
        ],
    )

    # ------------------ کنترل سوئیچ بین حالت‌ها (Tab Header) ------------------
    active_mode = {"mode": "single"}

    btn_mode_single = ft.Container(
        content=ft.Text(
            "تحلیل تک‌تصویر", size=11, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE
        ),
        bgcolor=ft.Colors.BLUE_700,
        padding=ft.Padding(12, 6, 12, 6),
        border_radius=6,
        ink=True,
    )
    btn_mode_ts = ft.Container(
        content=ft.Text(
            "پایش رشد زمانی (چنداستیجه)",
            size=11,
            weight=ft.FontWeight.BOLD,
            color=ft.Colors.GREY_700 if not is_dark else ft.Colors.GREY_300,
        ),
        bgcolor=ft.Colors.TRANSPARENT,
        padding=ft.Padding(12, 6, 12, 6),
        border_radius=6,
        ink=True,
    )

    def switch_to_single(e):
        active_mode["mode"] = "single"
        btn_mode_single.bgcolor = ft.Colors.BLUE_700
        btn_mode_single.content.color = ft.Colors.WHITE
        btn_mode_ts.bgcolor = ft.Colors.TRANSPARENT
        btn_mode_ts.content.color = (
            ft.Colors.GREY_700 if not is_dark else ft.Colors.GREY_300
        )
        single_view_content.visible = True
        timeseries_view_content.visible = False
        page.update()

    def switch_to_ts(e):
        active_mode["mode"] = "ts"
        btn_mode_ts.bgcolor = ft.Colors.TEAL_700
        btn_mode_ts.content.color = ft.Colors.WHITE
        btn_mode_single.bgcolor = ft.Colors.TRANSPARENT
        btn_mode_single.content.color = (
            ft.Colors.GREY_700 if not is_dark else ft.Colors.GREY_300
        )
        single_view_content.visible = False
        timeseries_view_content.visible = True
        page.update()

    btn_mode_single.on_click = switch_to_single
    btn_mode_ts.on_click = switch_to_ts

    header_toggle = ft.Container(
        content=ft.Row([btn_mode_single, btn_mode_ts], spacing=4),
        bgcolor=ft.Colors.GREY_200 if not is_dark else ft.Colors.GREY_800,
        padding=3,
        border_radius=8,
    )

    # ------------------ خروجی نهایی تب ------------------
    return ft.ListView(
        expand=True,
        spacing=10,
        padding=10,
        controls=[
            header_toggle,
            single_view_content,
            timeseries_view_content,
            ft.Container(height=30),
        ],
    )
