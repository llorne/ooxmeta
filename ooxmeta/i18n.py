from datetime import datetime

MONTHS_SHORT = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "ru": ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"],
}

STRINGS = {
    "en": {
        "mode_edit": "Edit",
        "mode_strip": "Strip",
        "files_header": "FILES",
        "btn_add": "Add files",
        "btn_clear": "Clear",
        "drop_title": "Drop Office files here",
        "drop_subtitle": "or click anywhere to browse",
        "drop_overlay": "Release to add files to queue",
        "inspector_header": "METADATA INSPECTOR",
        "inspector_empty_title": "No file selected",
        "inspector_empty_sub": "Add or select a document to inspect its OOXML properties",
        "badge_preview": "LIVE PREVIEW",
        "badge_diff": "APPLIED",
        "lbl_creator": "Creator",
        "lbl_last_mod_by": "Last Modified By",
        "lbl_created": "Created",
        "lbl_modified": "Modified",
        "lbl_total_time": "Edit Time",
        "lbl_revisions": "Revisions",
        "lbl_app": "Application",
        "lbl_company": "Company / Manager",
        "lbl_fs_times": "OS Timestamps",
        "unit_min": "{n} min",
        "presets_header": "PRESETS",
        "preset_study_3_4d": "Study 3\u20134d",
        "preset_today": "Today",
        "preset_anonymous": "Anonymous",
        "preset_save_tooltip": "Save current settings as a preset",
        "preset_dlg_title": "Save Preset",
        "preset_dlg_placeholder": "e.g. Work Report",
        "btn_save": "Save",
        "btn_cancel": "Cancel",
        "toast_preset_applied": "Preset applied: {name}",
        "toast_preset_saved": "Preset saved: {name}",
        "toast_preset_deleted": "Preset removed: {name}",
        "toast_copied": "Copied: {val}",
        "sec_identity": "IDENTITY",
        "lbl_author": "Author",
        "ph_author": "Leave empty to keep original",
        "chk_same_lmb": "Use same name for Last Modified By",
        "lbl_lmb_input": "Last Modified By",
        "btn_more_fields": "More fields",
        "lbl_title": "Document Title",
        "ph_title": "Leave empty to keep original",
        "lbl_company_in": "Company",
        "ph_company": "Leave empty to keep original",
        "chk_clear_printed": "Clear Last Printed date",
        "sec_dates": "TIMESTAMPS",
        "date_random": "Random",
        "date_manual": "Manual",
        "date_keep": "Keep",
        "date_keep_desc": "Original Created and Modified dates will remain untouched.",
        "chk_keep_created": "Keep original Created date",
        "lbl_days_ago": "Created days ago",
        "lbl_hours": "Hour window (0-23)",
        "chk_near_now": "Set Modified close to current time",
        "lbl_man_created": "Created (YYYY-MM-DD HH:MM)",
        "lbl_man_modified": "Modified (YYYY-MM-DD HH:MM)",
        "ph_original_kept": "Original date preserved",
        "lbl_scale": "Scale",
        "scale_7d": "7d",
        "scale_30d": "30d",
        "scale_1y": "1y",
        "scale_5y": "5y",
        "cal_time": "Time",
        "cal_now": "Now",
        "cal_apply": "Apply",
        "cal_tooltip": "Pick date & time",
        "sec_effort": "EDIT HISTORY",
        "time_auto": "Auto",
        "time_manual": "Manual",
        "lbl_minutes": "Minutes",
        "lbl_rev_count": "Revisions",
        "chk_rsid": "Append Word rsid session IDs",
        "chk_app_tag": "Normalize Application tag",
        "sec_strip": "METADATA SCRUB",
        "strip_title": "Clean Personal & Org Identifiers",
        "strip_desc": (
            "Strips identifying XML nodes from core.xml and app.xml while preserving "
            "document structure and Office compatibility schemas."
        ),
        "strip_fields_hdr": "FIELDS REMOVED / RESET",
        "chk_strip_dates": "Reset Created / Modified dates to current time",
        "sec_output": "OUTPUT",
        "lbl_destination": "Destination",
        "out_desktop": "Desktop",
        "out_alongside": "Alongside source",
        "out_custom": "Custom folder",
        "out_overwrite": "Overwrite source",
        "btn_browse": "Browse",
        "ph_custom_dir": "Select output directory...",
        "chk_sync_fs": "Sync OS file timestamps (Created / Modified)",
        "btn_process": "Process files",
        "btn_process_n": "Process {n} files",
        "btn_process_1": "Process 1 file",
        "btn_processing": "Processing {done} / {total}...",
        "btn_done": "Done \u00b7 {n} processed",
        "log_header": "LOG",
        "btn_open_folder": "Open folder",
        "btn_clear_log": "Clear",
        "log_ready": "Ready. Drop .docx, .pptx, or .xlsx files to begin.",
        "log_no_files": "No files queued.",
        "log_done": "[OK] {name} -> {out}  |  Created: {c}  |  Modified: {m}  |  Rev: {r}{t}",
        "log_stripped": "[STRIPPED] {name} -> {out}",
        "log_err": "[ERROR] {name}: {err}",
        "log_val_err": "[CHECK] {msg}",
        "log_summary": "Completed: {ok} succeeded, {err} failed.",
        "dlg_select_files": "Select Office files",
        "dlg_select_dir": "Select output folder",
        "file_filter": "Office Documents (*.docx *.pptx *.xlsx)",
        "err_days_int": "Days ago must be integers from 0 to 3650.",
        "err_days_order": "Minimum days ago cannot exceed maximum.",
        "err_hours_range": "Hour window values must be integers from 0 to 23.",
        "err_hours_order": "Start hour cannot exceed end hour.",
        "err_created_fmt": "Created date format must be YYYY-MM-DD HH:MM.",
        "err_modified_fmt": "Modified date format must be YYYY-MM-DD HH:MM.",
        "err_dates_order": "Modified date cannot be earlier than Created date.",
        "err_year_range": "Year must be between 1980 and 2099.",
        "err_minutes": "Edit time must be an integer >= 0.",
        "err_revisions": "Revisions must be an integer >= 1.",
        "err_custom_dir": "Specify a destination folder.",
        "tl_today": "Today",
        "tl_days_ago": "-{d}d",
        "tl_near_now": "Near now",
        "tl_between": "Random",
        "tl_invalid": "Check fields",
        "tl_window": "{s:02d}:00\u2013{e:02d}:59",
        "tl_kept": "Original kept",
        "tl_axis_7d": "-7d|-3d|Today",
        "tl_axis_30d": "-30d|-15d|Today",
        "tl_axis_1y": "-12m|-6m|Today",
        "tl_axis_5y": "-5y|-2.5y|Today",
    },
    "ru": {
        "mode_edit": "Правка",
        "mode_strip": "Очистка",
        "files_header": "ФАЙЛЫ",
        "btn_add": "Добавить",
        "btn_clear": "Очистить",
        "drop_title": "Перетащите файлы Office сюда",
        "drop_subtitle": "или нажмите для выбора вручную",
        "drop_overlay": "Отпустите, чтобы добавить в очередь",
        "inspector_header": "СВОЙСТВА ФАЙЛА",
        "inspector_empty_title": "Файл не выбран",
        "inspector_empty_sub": "Добавьте или выберите документ для просмотра метаданных OOXML",
        "badge_preview": "ПРЕДПРОСМОТР",
        "badge_diff": "ПРИМЕНЕНО",
        "lbl_creator": "Автор",
        "lbl_last_mod_by": "Кем изменён",
        "lbl_created": "Создан",
        "lbl_modified": "Изменён",
        "lbl_total_time": "Время правки",
        "lbl_revisions": "Ревизии",
        "lbl_app": "Программа",
        "lbl_company": "Компания / Менеджер",
        "lbl_fs_times": "Даты файла (ОС)",
        "unit_min": "{n} мин",
        "presets_header": "ПРЕСЕТЫ",
        "preset_study_3_4d": "Учёба 3\u20134д",
        "preset_today": "Сегодня",
        "preset_anonymous": "Анонимно",
        "preset_save_tooltip": "Сохранить текущие настройки как пресет",
        "preset_dlg_title": "Новый пресет",
        "preset_dlg_placeholder": "Например: Диплом",
        "btn_save": "Сохранить",
        "btn_cancel": "Отмена",
        "toast_preset_applied": "Применён пресет: {name}",
        "toast_preset_saved": "Пресет сохранён: {name}",
        "toast_preset_deleted": "Пресет удалён: {name}",
        "toast_copied": "Скопировано: {val}",
        "sec_identity": "АВТОРСТВО",
        "lbl_author": "Автор",
        "ph_author": "Оставьте пустым, чтобы не менять",
        "chk_same_lmb": "Тот же автор для «Кем изменён»",
        "lbl_lmb_input": "Кем изменён",
        "btn_more_fields": "Ещё поля",
        "lbl_title": "Название документа",
        "ph_title": "Оставьте пустым, чтобы не менять",
        "lbl_company_in": "Компания",
        "ph_company": "Оставьте пустым, чтобы не менять",
        "chk_clear_printed": "Очистить дату последней печати",
        "sec_dates": "ДАТЫ",
        "date_random": "Случайно",
        "date_manual": "Вручную",
        "date_keep": "Оставить",
        "date_keep_desc": "Исходные даты создания и изменения останутся без изменений.",
        "chk_keep_created": "Сохранить исходную дату создания",
        "lbl_days_ago": "Создан дней назад",
        "lbl_hours": "Часы суток (0-23)",
        "chk_near_now": "Дата изменения ближе к текущему времени",
        "lbl_man_created": "Создан (ГГГГ-ММ-ДД ЧЧ:ММ)",
        "lbl_man_modified": "Изменён (ГГГГ-ММ-ДД ЧЧ:ММ)",
        "ph_original_kept": "Останется исходная",
        "lbl_scale": "Шкала",
        "scale_7d": "7д",
        "scale_30d": "30д",
        "scale_1y": "1г",
        "scale_5y": "5л",
        "cal_time": "Время",
        "cal_now": "Сейчас",
        "cal_apply": "Применить",
        "cal_tooltip": "Выбрать дату и время",
        "sec_effort": "ИСТОРИЯ ПРАВОК",
        "time_auto": "Авто",
        "time_manual": "Вручную",
        "lbl_minutes": "Минуты",
        "lbl_rev_count": "Ревизии",
        "chk_rsid": "Добавлять rsid-сессии в Word",
        "chk_app_tag": "Заполнять тег Application (MS Office)",
        "sec_strip": "ОЧИСТКА МЕТАДАННЫХ",
        "strip_title": "Удаление личных и служебных полей",
        "strip_desc": (
            "Удаляет идентифицирующие узлы из core.xml и app.xml, сохраняя структуру "
            "документа и совместимость со схемами MS Office."
        ),
        "strip_fields_hdr": "УДАЛЯЕМЫЕ / СБРАСЫВАЕМЫЕ ПОЛЯ",
        "chk_strip_dates": "Сбросить даты создания и изменения на текущие",
        "sec_output": "СОХРАНЕНИЕ",
        "lbl_destination": "Куда сохранять",
        "out_desktop": "Рабочий стол",
        "out_alongside": "Рядом с исходником",
        "out_custom": "Выбранная папка",
        "out_overwrite": "Перезаписать исходник",
        "btn_browse": "Обзор",
        "ph_custom_dir": "Выберите папку назначения...",
        "chk_sync_fs": "Синхронизировать системные даты файла (ОС)",
        "btn_process": "Обработать файлы",
        "btn_process_n": "Обработать ({n})",
        "btn_process_1": "Обработать 1 файл",
        "btn_processing": "Обработка {done} / {total}...",
        "btn_done": "Готово \u00b7 обработано {n}",
        "log_header": "ЖУРНАЛ",
        "btn_open_folder": "Открыть папку",
        "btn_clear_log": "Очистить",
        "log_ready": "Готово. Перетащите файлы .docx, .pptx или .xlsx для начала.",
        "log_no_files": "Список файлов пуст.",
        "log_done": "[ОК] {name} -> {out}  |  Создан: {c}  |  Изменён: {m}  |  Рев: {r}{t}",
        "log_stripped": "[ОЧИЩЕНО] {name} -> {out}",
        "log_err": "[ОШИБКА] {name}: {err}",
        "log_val_err": "[ПРОВЕРКА] {msg}",
        "log_summary": "Завершено: успешно {ok}, ошибок {err}.",
        "dlg_select_files": "Выберите файлы Office",
        "dlg_select_dir": "Выберите папку для сохранения",
        "file_filter": "Документы Office (*.docx *.pptx *.xlsx)",
        "err_days_int": "Поля «дней назад» должны быть целыми числами от 0 до 3650.",
        "err_days_order": "Минимальное число дней не может быть больше максимального.",
        "err_hours_range": "Часы суток должны быть целыми числами от 0 до 23.",
        "err_hours_order": "Начальный час не может быть больше конечного.",
        "err_created_fmt": "Неверный формат даты создания (нужно ГГГГ-ММ-ДД ЧЧ:ММ).",
        "err_modified_fmt": "Неверный формат даты изменения (нужно ГГГГ-ММ-ДД ЧЧ:ММ).",
        "err_dates_order": "Дата изменения не может быть раньше даты создания.",
        "err_year_range": "Год должен быть в диапазоне от 1980 до 2099.",
        "err_minutes": "Время правки должно быть целым числом >= 0.",
        "err_revisions": "Число ревизий должно быть целым числом >= 1.",
        "err_custom_dir": "Укажите папку для сохранения.",
        "tl_today": "Сегодня",
        "tl_days_ago": "-{d}д",
        "tl_near_now": "Недавно",
        "tl_between": "Случайно",
        "tl_invalid": "Проверьте поля",
        "tl_window": "{s:02d}:00\u2013{e:02d}:59",
        "tl_kept": "Исходная",
        "tl_axis_7d": "-7д|-3д|Сегодня",
        "tl_axis_30d": "-30д|-15д|Сегодня",
        "tl_axis_1y": "-12м|-6м|Сегодня",
        "tl_axis_5y": "-5л|-2.5л|Сегодня",
    },
}


def tr(lang: str, key: str, **kwargs) -> str:
    table = STRINGS.get(lang, STRINGS["en"])
    text = table.get(key, STRINGS["en"].get(key, key))
    return text.format(**kwargs) if kwargs else text


def format_short_date(dt: datetime, lang: str, include_time: bool = False, include_year: bool = False) -> str:
    months = MONTHS_SHORT.get(lang, MONTHS_SHORT["en"])
    mon = months[dt.month - 1]
    base = f"{dt.day} {mon}" if lang == "ru" else f"{mon} {dt.day}"
    if include_year:
        base = f"{base} {dt.year}"
    if include_time:
        return f"{base}, {dt.strftime('%H:%M')}"
    return base


def _ru_plural(n: int, form1: str, form2: str, form5: str) -> str:
    n_abs = abs(n) % 100
    if 11 <= n_abs <= 19:
        return form5
    last = n_abs % 10
    if last == 1:
        return form1
    if 2 <= last <= 4:
        return form2
    return form5


def format_volume(lang: str, ext: str, words: int, slides: int, sheets: int, cells: int) -> str:
    if lang == "ru":
        if ext == ".docx":
            return f"{words} {_ru_plural(words, 'слово', 'слова', 'слов')}"
        if ext == ".pptx":
            s_lbl = _ru_plural(slides, "слайд", "слайда", "слайдов")
            w_lbl = _ru_plural(words, "слово", "слова", "слов")
            return f"{slides} {s_lbl} \u00b7 {words} {w_lbl}"
        sh_lbl = _ru_plural(sheets, "лист", "листа", "листов")
        c_lbl = _ru_plural(cells, "ячейка", "ячейки", "ячеек")
        return f"{sheets} {sh_lbl} \u00b7 {cells} {c_lbl}"

    if ext == ".docx":
        return f"{words} {'word' if words == 1 else 'words'}"
    if ext == ".pptx":
        s_lbl = "slide" if slides == 1 else "slides"
        w_lbl = "word" if words == 1 else "words"
        return f"{slides} {s_lbl} \u00b7 {words} {w_lbl}"
    sh_lbl = "sheet" if sheets == 1 else "sheets"
    c_lbl = "cell" if cells == 1 else "cells"
    return f"{sheets} {sh_lbl} \u00b7 {cells} {c_lbl}"


def format_file_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    kb = num_bytes / 1024.0
    if kb < 1024:
        return f"{kb:.1f} KB" if kb < 100 else f"{kb:.0f} KB"
    mb = kb / 1024.0
    return f"{mb:.2f} MB"
