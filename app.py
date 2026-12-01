import json
import os
from datetime import date, datetime, time, timedelta, timezone

import streamlit as st


DATA_FILE = os.path.join(os.path.dirname(__file__), "deadlines.json")
CATEGORIES = ["作業", "考試", "報告", "其他"]
REMINDER_LABELS = {
    "day_before_8am": "到期日前一天 08:00",
    "six_hours_before": "到期前 6 小時",
    "one_hour_before": "到期前 1 小時",
}
TAIPEI_TIMEZONE = timezone(timedelta(hours=8))


# 功能：合併事項的到期日期與時間並解析為 datetime。
# 輸入：包含 due_date、due_time 的事項字典。
# 回傳：解析後的到期 datetime；格式錯誤時由 strptime 拋出 ValueError。
def parse_due_datetime(event):
    return datetime.strptime(
        event["due_date"] + " " + event["due_time"],
        "%Y-%m-%d %H:%M",
    )


# 功能：檢查從 JSON 載入的單筆事項是否符合資料格式。
# 輸入：事項資料 event 與從 1 開始的資料序號 index。
# 回傳：無；資料不合法時拋出附有欄位資訊的 ValueError。
def validate_saved_event(event, index):
    required_string_fields = [
        "course_name",
        "title",
        "category",
        "due_date",
        "due_time",
        "summary",
        "source_text",
    ]
    if not isinstance(event, dict):
        raise ValueError(f"第 {index} 筆資料不是物件。")
    if type(event.get("id")) is not int:
        raise ValueError(f"第 {index} 筆資料的 id 必須是整數。")
    for field in required_string_fields:
        if not isinstance(event.get(field), str):
            raise ValueError(f"第 {index} 筆資料的 {field} 欄位缺少或不是文字。")
    if event["category"] not in CATEGORIES:
        raise ValueError(f"第 {index} 筆資料的類別無效。")
    reminders = event.get("read_reminders")
    if not isinstance(reminders, list) or not all(
        isinstance(code, str) for code in reminders
    ):
        raise ValueError(f"第 {index} 筆資料的 read_reminders 欄位格式錯誤。")
    try:
        parse_due_datetime(event)
    except ValueError as error:
        raise ValueError(f"第 {index} 筆資料的日期或時間格式錯誤。") from error


# 功能：將事項清單寫入 JSON，成功後以暫存檔取代正式檔案。
# 輸入：事項清單 events 與目標檔案路徑 path。
# 回傳：無；寫入失敗時拋出 OSError。
def save_events(events, path=DATA_FILE):
    temporary_path = path + ".tmp"
    try:
        with open(temporary_path, "w", encoding="utf-8") as file:
            json.dump(events, file, ensure_ascii=False, indent=2)
        # 完整寫入暫存檔後才取代原檔，避免寫入中斷留下半份 JSON。
        os.replace(temporary_path, path)
    except (OSError, TypeError) as error:
        raise OSError(f"無法儲存期限資料：{error}") from error


# 功能：載入並驗證 JSON 事項資料；新檔案會初始化為空清單。
# 輸入：JSON 檔案路徑 path。
# 回傳：通過格式驗證的事項清單；既有檔案損壞時拋出錯誤且不覆寫原檔。
def load_events(path=DATA_FILE):
    # 只有檔案不存在時才建立空清單；不能把既有壞檔當成空資料。
    if not os.path.exists(path):
        save_events([], path)
        return []

    # 解析或結構驗證失敗時明確回報，保留原始資料供修復。
    try:
        with open(path, "r", encoding="utf-8") as file:
            events = json.load(file)
    except json.JSONDecodeError as error:
        raise ValueError("deadlines.json 格式錯誤；原始檔案未被修改。") from error
    except UnicodeDecodeError as error:
        raise ValueError("deadlines.json 不是有效的 UTF-8 文字；原始檔案未被修改。") from error

    if not isinstance(events, list):
        raise ValueError("deadlines.json 最外層必須是 JSON 陣列；原始檔案未被修改。")
    for index, event in enumerate(events, start=1):
        validate_saved_event(event, index)
    return events


# 功能：依現有事項 ID 計算下一個可用的整數 ID。
# 輸入：事項清單 events。
# 回傳：大於現有所有 ID 的下一個整數；清單為空時回傳 1。
def get_next_id(events):
    largest_id = 0
    for event in events:
        if event["id"] > largest_id:
            largest_id = event["id"]
    return largest_id + 1


# 功能：驗證新增或編輯中的事項欄位與到期時間。
# 輸入：事項字典 event、目前時間 now，以及期限是否有變更 deadline_changed。
# 回傳：錯誤訊息清單；摘要可留空，其他必要欄位及期限依規則檢查。
def validate_event(event, now, deadline_changed=True):
    errors = []
    required_fields = {
        "course_name": "課程名稱",
        "title": "事項名稱",
        "category": "類別",
        "due_date": "到期日期",
        "due_time": "到期時間",
    }
    for field, label in required_fields.items():
        if not isinstance(event.get(field), str) or not event[field].strip():
            errors.append(f"{label}為必填欄位。")

    if event.get("category") not in CATEGORIES:
        errors.append("請選擇有效的事項類別。")

    try:
        due_datetime = parse_due_datetime(event)
    except (KeyError, TypeError, ValueError):
        due_datetime = None
        if "到期日期或時間格式不正確。" not in errors:
            errors.append("到期日期或時間格式不正確。")

    # 編輯非期限欄位時允許保留已過期事項；新增或更改期限才阻止過去時間。
    if deadline_changed and due_datetime is not None and due_datetime < now:
        errors.append("到期時間不可早於目前時間。")
    return errors


# 功能：建立新事項並配置唯一 ID 與初始未讀提醒狀態。
# 輸入：既有事項清單 events 與新事項字典 new_event。
# 回傳：加入新事項後的新清單，不修改傳入的清單。
def add_event(events, new_event):
    updated_events = [dict(event) for event in events]
    saved_event = dict(new_event)
    saved_event["id"] = get_next_id(events)
    saved_event["read_reminders"] = []
    updated_events.append(saved_event)
    return updated_events


# 功能：以指定欄位更新單筆事項，並保留其提醒已讀狀態。
# 輸入：事項清單 events、目標 ID event_id 與更新欄位 updates。
# 回傳：更新後的新清單；找不到目標時拋出 ValueError。
def update_event(events, event_id, updates):
    updated_events = []
    found = False
    for event in events:
        updated_event = dict(event)
        if event["id"] == event_id:
            updated_event.update(updates)
            updated_event["id"] = event_id
            updated_event["read_reminders"] = list(event["read_reminders"])
            found = True
        updated_events.append(updated_event)
    if not found:
        raise ValueError("找不到要修改的事項。")
    return updated_events


# 功能：從事項清單移除指定 ID 的事項。
# 輸入：事項清單 events 與要刪除的 ID event_id。
# 回傳：不含指定事項的新清單。
def delete_event(events, event_id):
    return [dict(event) for event in events if event["id"] != event_id]


# 功能：判斷是否已有相同課程、名稱及到期時間的事項。
# 輸入：事項清單 events、課程名稱 course_name、事項名稱 title、到期時間 due_datetime。
# 回傳：找到完全符合的事項時為 True，否則為 False。
def find_duplicate_event(events, course_name, title, due_datetime):
    for event in events:
        if (
            event["course_name"] == course_name.strip()
            and event["title"] == title.strip()
            and parse_due_datetime(event) == due_datetime
        ):
            return True
    return False


# 功能：取得系統目前時間或測試模式指定的時間。
# 輸入：測試模式旗標 use_test_time，以及測試日期 test_date、時間 test_time。
# 回傳：供倒數與提醒使用的 datetime；測試值無效時拋出 ValueError。
def get_current_time(use_test_time=False, test_date=None, test_time=None):
    if use_test_time:
        if not isinstance(test_date, date) or not isinstance(test_time, time):
            raise ValueError("測試模式需要有效的日期與時間。")
        return datetime.combine(test_date, test_time)
    return datetime.now()


# 功能：計算事項距離到期的倒數文字及過期狀態。
# 輸入：到期日期 due_date、到期時間 due_time 與目前時間 now。
# 回傳：(倒數或「已過期」文字, 是否已過期)。
def get_countdown(due_date, due_time, now):
    due_datetime = parse_due_datetime(
        {"due_date": due_date, "due_time": due_time}
    )
    remaining_seconds = int((due_datetime - now).total_seconds())
    # 到期當下即視為已過期，不顯示負數倒數。
    if remaining_seconds <= 0:
        return "已過期", True

    days = remaining_seconds // 86400
    hours = (remaining_seconds % 86400) // 3600
    minutes = (remaining_seconds % 3600) // 60
    return f"剩 {days} 天 {hours} 小時 {minutes} 分", False


# 功能：找出目前已觸發、尚未讀取且未被解除的提醒。
# 輸入：事項清單 events、目前時間 now，以及測試模式中已解除的提醒鍵。
# 回傳：包含事項、提醒代碼與顯示文字的待處理提醒清單。
def get_pending_reminders(events, now, dismissed_reminders=None):
    if dismissed_reminders is None:
        dismissed_reminders = []
    pending = []
    for event in events:
        due_datetime = parse_due_datetime(event)
        # 到期後只保留事項本身，不再列入待處理提醒。
        if now >= due_datetime:
            continue

        reminder_times = {
            "day_before_8am": datetime.combine(
                due_datetime.date() - timedelta(days=1),
                time(8, 0),
            ),
            "six_hours_before": due_datetime - timedelta(hours=6),
            "one_hour_before": due_datetime - timedelta(hours=1),
        }
        for code, reminder_time in reminder_times.items():
            reminder_key = f"{event['id']}:{code}"
            # 提醒時間已到、尚未在正式資料讀取，且未在測試模式解除時才顯示。
            if (
                now >= reminder_time
                and code not in event["read_reminders"]
                and reminder_key not in dismissed_reminders
            ):
                pending.append(
                    {
                        "event_id": event["id"],
                        "title": event["title"],
                        "course_name": event["course_name"],
                        "code": code,
                        "label": REMINDER_LABELS[code],
                    }
                )
    return pending


# 功能：整理尚未到期事項中已讀的提醒。
# 輸入：事項清單 events、目前時間 now、測試模式解除鍵及 test_mode 旗標。
# 回傳：包含事項、提醒資訊與解除鍵的已讀提醒清單。
def get_read_reminders(events, now, dismissed_reminders=None, test_mode=False):
    if dismissed_reminders is None:
        dismissed_reminders = []
    read_reminders = []
    for event in events:
        # 到期後的提醒不再顯示在已讀提醒區。
        if now >= parse_due_datetime(event):
            continue
        for code, label in REMINDER_LABELS.items():
            reminder_key = f"{event['id']}:{code}"
            if test_mode:
                # 測試模式只讀取 session 的解除狀態，不使用正式 JSON 狀態。
                is_read = reminder_key in dismissed_reminders
            else:
                is_read = code in event["read_reminders"]
            if is_read:
                read_reminders.append(
                    {
                        "event_id": event["id"],
                        "title": event["title"],
                        "course_name": event["course_name"],
                        "code": code,
                        "label": label,
                        "reminder_key": reminder_key,
                    }
                )
    return read_reminders


# 功能：將指定提醒標記為已讀。
# 輸入：事項清單 events、事項 ID event_id、提醒代碼 reminder_code 與測試模式旗標。
# 回傳：更新後的新清單；測試模式不修改正式資料中的已讀狀態。
def mark_reminder_read(events, event_id, reminder_code, test_mode=False):
    if reminder_code not in REMINDER_LABELS:
        raise ValueError("無效的提醒代碼。")
    updated_events = []
    found = False
    for event in events:
        updated_event = dict(event)
        updated_event["read_reminders"] = list(event["read_reminders"])
        if event["id"] == event_id:
            found = True
            if not test_mode and reminder_code not in updated_event["read_reminders"]:
                updated_event["read_reminders"].append(reminder_code)
        updated_events.append(updated_event)
    if not found:
        raise ValueError("找不到提醒所屬的事項。")
    return updated_events


# 功能：將指定提醒從已讀狀態改回未讀。
# 輸入：事項清單 events、事項 ID event_id 與提醒代碼 reminder_code。
# 回傳：更新後的新清單；提醒代碼或事項不存在時拋出 ValueError。
def mark_reminder_unread(events, event_id, reminder_code):
    if reminder_code not in REMINDER_LABELS:
        raise ValueError("無效的提醒代碼。")
    updated_events = []
    found = False
    for event in events:
        updated_event = dict(event)
        updated_event["read_reminders"] = list(event["read_reminders"])
        if event["id"] == event_id:
            found = True
            if reminder_code in updated_event["read_reminders"]:
                updated_event["read_reminders"].remove(reminder_code)
        updated_events.append(updated_event)
    if not found:
        raise ValueError("找不到提醒所屬的事項。")
    return updated_events


# 功能：依課程與類別篩選事項，並按到期時間由近到遠排序。
# 輸入：事項清單 events、課程篩選 course_name 與類別篩選 category。
# 回傳：符合條件且已排序的事項副本清單。
def filter_events(events, course_name="全部", category="全部"):
    filtered_events = []
    for event in events:
        if course_name != "全部" and event["course_name"] != course_name:
            continue
        if category != "全部" and event["category"] != category:
            continue
        filtered_events.append(dict(event))
    filtered_events.sort(key=parse_due_datetime)
    return filtered_events


# 功能：跳脫 iCalendar 文字欄位中的反斜線、換行、逗號與分號。
# 輸入：原始文字 value。
# 回傳：符合 iCalendar 文字跳脫規則的字串。
def escape_ics_text(value):
    return (
        value.replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )


# 功能：將 timedelta 格式化為 iCalendar 使用的期間字串。
# 輸入：可正可負的時間差 duration。
# 回傳：例如 -PT6H 或 -P1DT15H59M 的期間字串。
def format_ics_duration(duration):
    total_seconds = int(duration.total_seconds())
    sign = "-" if total_seconds < 0 else ""
    total_seconds = abs(total_seconds)
    days, total_seconds = divmod(total_seconds, 86400)
    hours, total_seconds = divmod(total_seconds, 3600)
    minutes, seconds = divmod(total_seconds, 60)

    date_part = f"{days}D" if days else ""
    time_parts = []
    if hours:
        time_parts.append(f"{hours}H")
    if minutes:
        time_parts.append(f"{minutes}M")
    if seconds:
        time_parts.append(f"{seconds}S")
    time_part = f"T{''.join(time_parts)}" if time_parts else ""
    if not date_part and not time_part:
        return "PT0S"
    return f"{sign}P{date_part}{time_part}"


# 功能：將事項清單轉成含三種顯示提醒的 iCalendar 文字。
# 輸入：事項清單 events。
# 回傳：完整 VCALENDAR 字串；事件時間按台灣 UTC+08:00 轉成 UTC 匯出。
def export_ics(events):
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//NCU//Course Deadline Dashboard//ZH",
        "CALSCALE:GREGORIAN",
    ]
    for event in events:
        due_datetime = parse_due_datetime(event)
        # 資料中的日期時間視為台灣時間，轉成 UTC 以避免匯入端時區不同而偏移。
        start = due_datetime.replace(
            tzinfo=TAIPEI_TIMEZONE
        ).astimezone(timezone.utc)
        end = start + timedelta(minutes=30)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        # 前一天 08:00 是固定台灣鐘點，需按每筆到期時刻計算相對 TRIGGER。
        reminder_times = [
            datetime.combine(
                due_datetime.date() - timedelta(days=1),
                time(8, 0),
            ),
            due_datetime - timedelta(hours=6),
            due_datetime - timedelta(hours=1),
        ]
        triggers = [
            format_ics_duration(reminder_time - due_datetime)
            for reminder_time in reminder_times
        ]
        description_lines = [
            f"課程：{event['course_name']}",
            f"類別：{event['category']}",
        ]
        if event["summary"].strip():
            description_lines.append(f"摘要：{event['summary']}")
        description = "\n".join(description_lines)
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:deadline-{event['id']}@course-deadline-dashboard.local",
                f"DTSTAMP:{stamp}",
                f"DTSTART:{start.strftime('%Y%m%dT%H%M%SZ')}",
                f"DTEND:{end.strftime('%Y%m%dT%H%M%SZ')}",
                f"SUMMARY:{escape_ics_text(event['title'])}",
                f"DESCRIPTION:{escape_ics_text(description)}",
                f"CATEGORIES:{escape_ics_text(event['category'])}",
            ]
        )
        for trigger in triggers:
            lines.extend(
                [
                    "BEGIN:VALARM",
                    "ACTION:DISPLAY",
                    f"DESCRIPTION:{escape_ics_text(event['title'])}",
                    f"TRIGGER:{trigger}",
                    "END:VALARM",
                ]
            )
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# 功能：顯示並清除 session 中暫存的一次性成功或警告訊息。
# 輸入：無；讀取 Streamlit session state。
# 回傳：無；直接更新頁面。
def show_flash_message():
    message = st.session_state.pop("flash_message", None)
    if message:
        message_type = st.session_state.pop("flash_type", "success")
        if message_type == "warning":
            st.warning(message)
        else:
            st.success(message)


# 功能：儲存事項、暫存操作結果訊息，並在成功後重新執行頁面。
# 輸入：事項清單 events、訊息 message、警告旗標 warning，以及成功後要清除的 session state 鍵。
# 回傳：無；儲存失敗時顯示錯誤且不回報成功。
def save_and_refresh(events, message, warning=False, clear_session_keys=()):
    try:
        save_events(events)
    except OSError as error:
        # 儲存失敗即停止後續成功提示與重新整理。
        st.error(str(error))
        return
    for key in clear_session_keys:
        st.session_state.pop(key, None)
    st.session_state["flash_message"] = message
    st.session_state["flash_type"] = "warning" if warning else "success"
    st.rerun()


# 功能：顯示單筆事項資訊、編輯表單及刪除操作。
# 輸入：事項字典 event 與目前時間 now。
# 回傳：無；直接繪製介面並處理使用者操作。
def render_event_card(event, now):
    countdown, is_expired = get_countdown(
        event["due_date"],
        event["due_time"],
        now,
    )
    status = "已過期" if is_expired else countdown
    with st.expander(
        f"{event['course_name']}｜{event['title']}｜"
        f"{event['category']}｜{status}"
    ):
        st.write(f"**到期時間：** {event['due_date']} {event['due_time']}")
        if event["summary"].strip():
            st.write(f"**公告重點：** {event['summary']}")
        if event["source_text"]:
            st.text_area(
                "公告原文",
                value=event["source_text"],
                key=f"source_{event['id']}",
                height=100,
                disabled=True,
            )

        form_version = st.session_state.get("edit_form_version", 0)
        with st.form(f"edit_form_{event['id']}_{form_version}"):
            edit_course = st.text_input(
                "課程名稱",
                value=event["course_name"],
                key=f"edit_course_{event['id']}_{form_version}",
            )
            edit_title = st.text_input(
                "事項名稱",
                value=event["title"],
                key=f"edit_title_{event['id']}_{form_version}",
            )
            edit_category = st.selectbox(
                "類別",
                CATEGORIES,
                index=CATEGORIES.index(event["category"]),
                key=f"edit_category_{event['id']}_{form_version}",
            )
            edit_date = st.date_input(
                "到期日期",
                value=date.fromisoformat(event["due_date"]),
                key=f"edit_date_{event['id']}_{form_version}",
            )
            edit_time = st.time_input(
                "到期時間",
                value=datetime.strptime(event["due_time"], "%H:%M").time(),
                step=60,
                key=f"edit_time_{event['id']}_{form_version}",
            )
            edit_summary = st.text_area(
                "公告重點摘要（選填）",
                value=event["summary"],
                key=f"edit_summary_{event['id']}_{form_version}",
            )
            edit_source = st.text_area(
                "公告原文",
                value=event["source_text"],
                key=f"edit_source_{event['id']}_{form_version}",
            )
            edit_submitted = st.form_submit_button("儲存修改")

        if edit_submitted:
            updates = {
                "course_name": edit_course.strip(),
                "title": edit_title.strip(),
                "category": edit_category,
                "due_date": edit_date.strftime("%Y-%m-%d"),
                "due_time": edit_time.strftime("%H:%M"),
                "summary": edit_summary.strip(),
                "source_text": edit_source.strip(),
            }
            deadline_changed = (
                updates["due_date"] != event["due_date"]
                or updates["due_time"] != event["due_time"]
            )
            errors = validate_event(
                updates,
                datetime.now(),
                deadline_changed=deadline_changed,
            )
            if errors:
                for error in errors:
                    st.error(error)
            else:
                updated_events = update_event(events, event["id"], updates)
                st.session_state["edit_form_version"] = form_version + 1
                save_and_refresh(updated_events, "課業事項已修改。")

        delete_confirmed = st.checkbox(
            "確認刪除此事項",
            key=f"delete_confirm_{event['id']}",
        )
        if st.button(
            "刪除此事項",
            key=f"delete_{event['id']}",
            disabled=not delete_confirmed,
        ):
            save_and_refresh(
                delete_event(events, event["id"]),
                "課業事項已刪除。",
            )


# 功能：初始化並繪製整個課程期限儀表板，整合新增、提醒、清單與匯出流程。
# 輸入：無；讀取 Streamlit 控制項、session state 與 JSON 資料。
# 回傳：無；資料載入錯誤時顯示訊息並停止頁面執行。
def main():
    st.set_page_config(page_title="課程公告期限儀表板", page_icon="📚", layout="wide")
    st.title("📚 課程公告期限儀表板")
    st.caption("把課程公告整理成可確認、可追蹤的課業期限。")
    show_flash_message()

    if st.sidebar.button("重新整理資料"):
        st.rerun()

    test_mode = st.sidebar.checkbox("使用測試時間")
    test_date = date.today()
    test_time = datetime.now().time().replace(second=0, microsecond=0)
    if test_mode:
        test_date = st.sidebar.date_input("測試日期", value=test_date)
        test_time = st.sidebar.time_input("測試時間", value=test_time)
    now = get_current_time(test_mode, test_date, test_time)
    if test_mode:
        st.sidebar.info(f"目前使用測試時間：{now:%Y-%m-%d %H:%M}")

    try:
        events = load_events()
    except (OSError, ValueError) as error:
        # 資料無法讀取時不以空清單繼續，避免使用者誤以為資料已清空。
        st.error(f"無法讀取期限資料：{error}")
        st.stop()

    st.divider()
    st.subheader("24 小時內到期")
    urgent_events = []
    for event in events:
        due_datetime = parse_due_datetime(event)
        if now < due_datetime <= now + timedelta(hours=24):
            urgent_events.append(event)
    urgent_events.sort(key=parse_due_datetime)
    if urgent_events:
        for event in urgent_events:
            countdown, _ = get_countdown(event["due_date"], event["due_time"], now)
            urgent_message = (
                f"**{event['course_name']}｜{event['title']}**　"
                f"{event['due_date']} {event['due_time']}（{countdown}）"
            )
            if event["summary"].strip():
                urgent_message += f"\n\n公告重點：{event['summary']}"
            st.warning(urgent_message)
    else:
        st.info("目前沒有 24 小時內到期的事項。")

    st.subheader("待處理提醒")
    if "test_dismissed_reminders" not in st.session_state:
        st.session_state["test_dismissed_reminders"] = []
    pending_reminders = get_pending_reminders(
        events,
        now,
        st.session_state["test_dismissed_reminders"] if test_mode else [],
    )
    if pending_reminders:
        for reminder in pending_reminders:
            columns = st.columns([5, 1])
            columns[0].info(
                f"{reminder['course_name']}｜{reminder['title']}："
                f"{reminder['label']}提醒"
            )
            button_key = (
                f"read_{reminder['event_id']}_{reminder['code']}_"
                f"{'test' if test_mode else 'normal'}"
            )
            if columns[1].button("標記已讀", key=button_key):
                if test_mode:
                    reminder_key = f"{reminder['event_id']}:{reminder['code']}"
                    st.session_state["test_dismissed_reminders"].append(reminder_key)
                    st.rerun()
                updated_events = mark_reminder_read(
                    events,
                    reminder["event_id"],
                    reminder["code"],
                )
                save_and_refresh(updated_events, "提醒已標記為已讀。")
    else:
        st.info("目前沒有待處理提醒。")

    st.subheader("新增課業事項")
    with st.form("add_event_form", clear_on_submit=True):
        source_text = st.text_area("貼上課程公告（選填）")
        course_name = st.text_input("課程名稱")
        title = st.text_input("事項名稱")
        category = st.selectbox("類別", CATEGORIES)
        due_date = st.date_input("到期日期", value=date.today() + timedelta(days=1))
        due_time = st.time_input(
            "到期時間",
            value=time(23, 59),
            step=60,
        )
        summary = st.text_area("公告重點摘要（選填）")
        add_submitted = st.form_submit_button("核對並新增")

    if add_submitted:
        new_event = {
            "course_name": course_name.strip(),
            "title": title.strip(),
            "category": category,
            "due_date": due_date.strftime("%Y-%m-%d"),
            "due_time": due_time.strftime("%H:%M"),
            "summary": summary.strip(),
            "source_text": source_text.strip(),
        }
        errors = validate_event(new_event, datetime.now())
        if errors:
            for error in errors:
                st.error(error)
        else:
            new_due_datetime = parse_due_datetime(new_event)
            duplicate_found = find_duplicate_event(
                events,
                new_event["course_name"],
                new_event["title"],
                new_due_datetime,
            )
            if duplicate_found:
                st.session_state["pending_duplicate_event"] = new_event
                st.session_state["confirm_duplicate_add"] = False
            else:
                st.session_state.pop("pending_duplicate_event", None)
                st.session_state.pop("confirm_duplicate_add", None)
                save_and_refresh(
                    add_event(events, new_event),
                    "課業事項已新增。",
                )

    pending_duplicate_event = st.session_state.get("pending_duplicate_event")
    if pending_duplicate_event is not None:
        st.warning(
            "可能已有相同事項："
            f"{pending_duplicate_event['course_name']}｜"
            f"{pending_duplicate_event['title']}｜"
            f"{pending_duplicate_event['due_date']} "
            f"{pending_duplicate_event['due_time']}。目前尚未儲存。"
        )
        st.checkbox("仍要新增", key="confirm_duplicate_add")
        if st.button("再次新增", key="confirm_duplicate_add_button"):
            if st.session_state["confirm_duplicate_add"]:
                save_and_refresh(
                    add_event(events, pending_duplicate_event),
                    "已確認並新增可能重複的課業事項。",
                    clear_session_keys=(
                        "pending_duplicate_event",
                        "confirm_duplicate_add",
                    ),
                )
            else:
                st.warning("請先勾選「仍要新增」再確認。")

    st.subheader("已讀提醒")
    read_reminders = get_read_reminders(
        events,
        now,
        st.session_state["test_dismissed_reminders"] if test_mode else [],
        test_mode=test_mode,
    )
    if read_reminders:
        for reminder in read_reminders:
            columns = st.columns([5, 1])
            columns[0].info(
                f"{reminder['course_name']}｜{reminder['title']}："
                f"{reminder['label']}（已讀）"
            )
            button_key = (
                f"unread_{reminder['event_id']}_{reminder['code']}_"
                f"{'test' if test_mode else 'normal'}"
            )
            if columns[1].button("改回未讀", key=button_key):
                if test_mode:
                    st.session_state["test_dismissed_reminders"].remove(
                        reminder["reminder_key"]
                    )
                    st.rerun()
                updated_events = mark_reminder_unread(
                    events,
                    reminder["event_id"],
                    reminder["code"],
                )
                save_and_refresh(updated_events, "提醒已改回未讀。")
    else:
        st.info("目前沒有未過期且已讀的提醒。")

    st.divider()
    st.subheader("期限清單")
    course_options = ["全部"]
    for event in events:
        if event["course_name"] not in course_options:
            course_options.append(event["course_name"])
    filter_columns = st.columns(2)
    selected_course = filter_columns[0].selectbox("依課程篩選", course_options)
    selected_category = filter_columns[1].selectbox(
        "依類別篩選",
        ["全部"] + CATEGORIES,
    )
    visible_events = filter_events(events, selected_course, selected_category)
    upcoming_events = []
    expired_events = []
    for event in visible_events:
        if parse_due_datetime(event) <= now:
            expired_events.append(event)
        else:
            upcoming_events.append(event)

    st.markdown("#### 尚未到期")
    if not upcoming_events:
        st.info("目前沒有符合條件的未到期事項。")
    for event in upcoming_events:
        render_event_card(event, now)

    st.subheader("已過期事項")
    if not expired_events:
        st.info("目前沒有符合篩選條件的過期事項。")
    for event in expired_events:
        render_event_card(event, now)

    st.divider()
    st.subheader("匯出日曆")
    if events:
        st.download_button(
            "下載 .ics 行事曆檔案",
            data=export_ics(events),
            file_name="course-deadlines.ics",
            mime="text/calendar",
        )
        st.caption("下載後仍需在手機或日曆 App 中確認匯入；網頁關閉後的提醒由日曆 App 負責。")
    else:
        st.info("新增課業事項後即可匯出 .ics。")

    with st.expander("AI 公告整理"):
        st.info(
            "AI 擷取尚未啟用。你可以先使用手動模式；此版本不會把公告傳送到外部服務。"
        )


if __name__ == "__main__":
    main()
