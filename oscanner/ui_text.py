"""Texts of the scanner's own window. Unrelated to lang/, which reads the game's text.

Scan messages are written in English, also in the log file, and translated here for display."""
from __future__ import annotations

import ctypes
import re

LANGUAGES = {"en": "English", "vi": "Tiếng Việt"}

TEXTS = {
    "help": (
        "1.  In the game (English), open your bag and clear any filters.\n"
        "2.  Click Scan, then let go of the mouse.\n"
        "3.  When you hear a sound, open the character screen and let go again.\n"
        "F12 or moving the mouse stops the scan.",
        "1.  Trong game (để tiếng Anh), mở túi đồ và bỏ hết bộ lọc.\n"
        "2.  Bấm Quét, rồi thả chuột ra.\n"
        "3.  Khi nghe tiếng báo, mở màn hình nhân vật rồi lại thả chuột ra.\n"
        "Nhấn F12 hoặc di chuột để dừng quét."),
    "what": ("Scan", "Quét những gì"),
    "artifacts": ("Artifacts", "Thánh di vật"),
    "weapons": ("Weapons", "Vũ khí"),
    "characters": ("Characters", "Nhân vật"),
    "stars": ("Minimum stars", "Số sao tối thiểu"),
    "stars_weapons": ("Minimum stars (equipped ones are always kept)",
                      "Số sao tối thiểu (đang trang bị thì luôn giữ)"),
    "names": ("Names in your game", "Tên trong game của bạn"),
    "traveler_name": ("Traveler", "Nhà Lữ Hành (Traveler)"),
    "wanderer_name": ("Wanderer", "Wanderer"),
    "manekin_names": ("Manekin, Manekina", "Manekin, Manekina"),
    "update": ("Check online for new characters and items first",
               "Kiểm tra nhân vật và vật phẩm mới trên mạng trước khi quét"),
    "scan": ("Scan", "Quét"),
    "stop": ("Stop", "Dừng"),
    "results": ("Open results", "Mở kết quả"),
    "light": ("Light", "Sáng"),
    "dark": ("Dark", "Tối"),
    "ready": ("Ready", "Sẵn sàng"),
    "starting": ("Starting...", "Đang bắt đầu..."),
    "stopping": ("Stopping...", "Đang dừng..."),
    "progress": ("{stage}: {done}", "{stage}: {done}"),
    "progress_of": ("{stage}: {done} of {total}", "{stage}: {done} / {total}"),
    "done": ("Done: {counts} saved to {file}", "Xong: đã lưu {counts} vào {file}"),
    "done_notes": ("Done: {counts} saved to {file}. {notes} notes to check below.",
                   "Xong: đã lưu {counts} vào {file}. Có {notes} ghi chú cần xem bên dưới."),
    "partial": ("Stopped early ({reason}). Do not import {file}: it is incomplete.",
                "Đã dừng sớm ({reason}). Đừng nhập {file}: file này chưa đủ."),
    "nothing": ("nothing", "0 mục"),
}

# Words inside messages
WORDS = {
    "artifacts": "thánh di vật", "weapons": "vũ khí", "characters": "nhân vật",
    "artifact": "thánh di vật", "weapon": "vũ khí",
    "Capturing artifacts": "Đang chụp thánh di vật", "Capturing weapons": "Đang chụp vũ khí",
    "Capturing characters": "Đang chụp nhân vật", "Reading": "Đang đọc chữ",
    "flower": "hoa", "plume": "lông vũ", "sands": "đồng hồ", "goblet": "ly", "circlet": "nón",
    "sword": "kiếm đơn", "claymore": "trọng kiếm", "polearm": "vũ khí cán dài", "bow": "cung",
    "catalyst": "pháp khí", "True": "có", "False": "không", "none": "không có",
    "auto": "đánh thường", "skill": "kỹ năng", "burst": "nộ",
}

ADMIN = " If the game runs as administrator, start the scanner as administrator too."
ADMIN_VI = " Nếu game chạy bằng quyền quản trị thì cũng phải mở Oscanner bằng quyền quản trị."

# English message -> Vietnamese. {} is any text; {0}, {1}... put it back, itself translated.
MESSAGES = [
    (" ! {}", " ! {0}"),
    ("Oscanner {}, administrator: {}", "Oscanner {0}, quyền quản trị: {1}"),
    ("Note: not running as administrator. Genshin normally does, and then ignores clicks from this "
     "scanner. Close it and choose 'Run as administrator'.",
     "Lưu ý: Oscanner chưa chạy bằng quyền quản trị. Genshin thường có quyền này và sẽ bỏ qua cú bấm "
     "của Oscanner. Hãy đóng lại rồi chọn 'Run as administrator'."),
    ("Updating name lists to {}", "Đang cập nhật danh sách tên lên bản {0}"),
    ("Name list update failed ({}); using the saved copy",
     "Không cập nhật được danh sách tên ({0}); dùng bản đã lưu"),
    ("Genshin Optimizer list update failed ({}); using the saved copy",
     "Không cập nhật được danh sách của Genshin Optimizer ({0}); dùng bản đã lưu"),
    ("Genshin Optimizer now supports: {}", "Genshin Optimizer vừa hỗ trợ thêm: {0}"),
    ("The name lists could not be saved: {}", "Không lưu được danh sách tên: {0}"),
    ("Game window {}x{} at {},{}", "Cửa sổ game {0}x{1} tại {2},{3}"),
    ("Genshin Impact window not found. Start the game first.",
     "Không tìm thấy cửa sổ Genshin Impact. Hãy mở game trước."),
    ("Click the game window once to start (waiting {} s)...",
     "Bấm vào cửa sổ game một lần để bắt đầu (chờ {0} giây)..."),
    ("The game was not brought to the front.", "Cửa sổ game chưa được đưa ra phía trước."),
    ("The game window must be fully visible on your main monitor.",
     "Cửa sổ game phải nằm trọn trên màn hình chính."),
    ("Unsupported window size {}: use a 16:9 or 16:10 resolution",
     "Không hỗ trợ cửa sổ cỡ {0}: hãy dùng độ phân giải 16:9 hoặc 16:10"),
    ("Open your bag in the game (English UI, mouse and keyboard mode).",
     "Hãy mở túi đồ trong game (giao diện tiếng Anh, chế độ chuột và bàn phím)."),
    ("Open the character screen in the game (English UI).",
     "Hãy mở màn hình nhân vật trong game (giao diện tiếng Anh)."),
    ("Open the character screen in the game first (English UI).",
     "Hãy mở màn hình nhân vật trong game trước (giao diện tiếng Anh)."),
    ("Let go of the mouse. The scan starts when it has been still for a second.",
     "Hãy thả chuột ra. Chuột đứng yên một giây là bắt đầu quét."),
    ("Scanning. F12 or moving the mouse stops it.", "Đang quét. Nhấn F12 hoặc di chuột để dừng."),
    ("The bag shows {} {}", "Túi đồ có {0} {1}"),
    ("Captured {} {} in {} s", "Đã chụp {0} {1} trong {2} giây"),
    ("Not a weapon: {}, '{}'", "Không phải vũ khí: {0}, '{1}'"),
    ("Title changed from '{}' to '{}': reading again", "Trang đổi từ '{0}' sang '{1}': đọc lại"),
    ("Done in {} s", "Xong sau {0} giây"),
    ("Finished -> {}", "Hoàn tất -> {0}"),
    ("{} of {} characters exported, {} not supported by Genshin Optimizer",
     "Đã xuất {0} / {1} nhân vật, {2} không được Genshin Optimizer hỗ trợ"),
    ("{} of {} {} exported, {} below {} stars, {} ores ignored",
     "Đã xuất {0} / {1} {2}, {3} món dưới {4} sao, bỏ qua {5} quặng"),
    ("{} of {} {} exported, {} below {} stars", "Đã xuất {0} / {1} {2}, {3} món dưới {4} sao"),
    ("{} weapons linked to a character", "{0} vũ khí đã gắn với nhân vật"),
    # stops
    ("STOPPED EARLY: {}. This file is incomplete; importing it can make Genshin Optimizer treat the "
     "missing items as gone.",
     "ĐÃ DỪNG SỚM: {0}. File này chưa đủ; nếu nhập vào, Genshin Optimizer có thể coi các món còn thiếu "
     "là đã mất."),
    ("Stopped after {} cards: {}", "Đã dừng sau {0} thẻ: {1}"),
    ("Stopped before the scan started.", "Đã dừng trước khi quét."),
    ("Stopped by mouse input: {}; own inputs seen: {}",
     "Dừng vì có thao tác chuột: {0}; số thao tác của Oscanner: {1}"),
    ("Stopped: cursor at {},{} instead of {}", "Đã dừng: con trỏ ở {0},{1} thay vì {2}"),
    ("F12 pressed", "đã nhấn F12"),
    ("Stop pressed", "đã bấm Dừng"),
    ("stopped by you", "bạn đã dừng"),
    ("cancelled while reading", "bị hủy khi đang đọc"),
    ("mouse used", "bạn đã dùng chuột"),
    ("mouse moved", "chuột bị di chuyển"),
    ("the game lost focus", "cửa sổ game không còn ở phía trước"),
    ("the cursor could not be moved", "không di chuyển được con trỏ"),
    ("the mouse kept moving or the game was not in front",
     "chuột vẫn di chuyển hoặc cửa sổ game không ở phía trước"),
    ("{}; still stopping if the cursor is moved away", "{0}; vẫn dừng nếu con trỏ bị di chuyển"),
    # errors
    ("Clicks have no effect." + ADMIN, "Bấm chuột không có tác dụng." + ADMIN_VI),
    ("Scrolling has no effect." + ADMIN, "Cuộn chuột không có tác dụng." + ADMIN_VI),
    ("The next character did not open." + ADMIN, "Không mở được nhân vật tiếp theo." + ADMIN_VI),
    ("Could not open the {} page. Open your bag in the game first (English UI), then start the scan." + ADMIN,
     "Không mở được trang {0}. Hãy mở túi đồ trong game trước (giao diện tiếng Anh) rồi quét." + ADMIN_VI),
    ("No items found where the bag should be. Open the bag in mouse and keyboard mode and clear any filter.",
     "Không thấy món nào ở chỗ túi đồ. Hãy mở túi đồ ở chế độ chuột và bàn phím, và bỏ hết bộ lọc."),
    ("The character screen was closed or could not be read.",
     "Màn hình nhân vật đã bị đóng hoặc không đọc được."),
    ("Could not save the game view: {}", "Không lưu được ảnh màn hình game: {0}"),
    ("Saved the game view to {}", "Đã lưu ảnh màn hình game vào {0}"),
    ("The options could not be saved: {}", "Không lưu được tùy chọn: {0}"),
    ("config.json could not be read ({}). Using defaults; copy: {}",
     "Không đọc được config.json ({0}). Đang dùng tùy chọn mặc định; bản sao: {1}"),
    ("Could not scan: {}", "Không quét được: {0}"),
    ("Unexpected error: {}", "Lỗi không mong đợi: {0}"),
    ("Unexpected error", "Lỗi không mong đợi"),
    # notes about the whole scan
    ("invalid: {}", "không hợp lệ: {0}"),
    ("skipped, not opened in time: {}", "bỏ qua vì không được mở kịp: {0}"),
    ("without artifacts: {}", "không đeo thánh di vật: {0}"),
    ("the game shows {} {} but {} were found (is a filter active?)",
     "game báo có {0} {1} nhưng chỉ thấy {2} (có đang bật bộ lọc không?)"),
    ("{} was read as the owner of {} weapons ({}): kept {}, where the name matches exactly",
     "{0} bị đọc là chủ của {1} vũ khí ({2}): giữ {3}, nơi tên khớp hoàn toàn"),
    ("{} was read as the owner of {} weapons ({}): owner left empty on all",
     "{0} bị đọc là chủ của {1} vũ khí ({2}): để trống chủ của tất cả"),
    ("{} has no weapon in this scan: a weapon's owner was misread or missed",
     "{0} không có vũ khí trong lần quét này: chủ của một vũ khí bị đọc sai hoặc sót"),
    ("{} wears artifacts, but no weapon was found for them",
     "{0} có đeo thánh di vật nhưng không tìm thấy vũ khí"),
    ("{} owns items but is missing from the character list",
     "{0} có trang bị nhưng không có trong danh sách nhân vật"),
    ("Tartaglia raises the normal attack level shown for his party by 1: check the auto level of the "
     "characters in his party",
     "Tartaglia tăng 1 cấp đánh thường hiển thị cho cả đội: hãy kiểm tra cấp đánh thường của các nhân "
     "vật trong đội"),
    # notes about one item
    ("could not be read ({})", "không đọc được ({0})"),
    ("incomplete, NOT exported", "thiếu thông tin, KHÔNG xuất"),
    ("{} level {} is impossible at ascension {}, constellation {}",
     "cấp {0} {1} không thể có ở đột phá {2}, cung mệnh {3}"),
    ("level not found in '{}'", "không thấy cấp trong '{0}'"),
    ("level not found", "không đọc được cấp"),
    ("{} level not found", "không đọc được cấp {0}"),
    ("{} talent levels found instead of 3", "đọc được {0} cấp thiên phú thay vì 3"),
    ("bad level {} for {} stars", "cấp {0} không hợp lệ với {1} sao"),
    ("constellation {} does not fit the raised talents ({}): talents left out",
     "cung mệnh {0} không khớp với thiên phú được tăng ({1}): bỏ qua thiên phú"),
    ("constellation not found", "không đọc được cung mệnh"),
    ("duplicate stat", "chỉ số bị trùng"),
    ("equipped, but the owner could not be read", "đang được trang bị nhưng không đọc được chủ"),
    ("identical to the previous {}: a real duplicate, or a missed click",
     "giống hệt {0} trước đó: trùng thật hoặc bấm trượt"),
    ("impossible {}-star substat {} {}", "chỉ số phụ {1} {2} không thể có ở {0} sao"),
    ("main stat not found", "không đọc được chỉ số chính"),
    ("slot not found", "không đọc được vị trí"),
    ("slot text says {}, name says {}", "dòng vị trí ghi {0}, còn tên là {1}"),
    ("read {} substats, expected at least {}", "đọc được {0} chỉ số phụ, đáng lẽ ít nhất {1}"),
    ("refinement not found, exported as 1", "không đọc được bậc tinh luyện, xuất là 1"),
    ("the Traveler's element could not be read", "không đọc được nguyên tố của Nhà Lữ Hành"),
    ("owner read as {}, who cannot use a {}: owner left empty",
     "chủ đọc được là {0}, không dùng được {1}: để trống chủ"),
    ("owner '{}' is not supported by Genshin Optimizer", "chủ '{0}' không được Genshin Optimizer hỗ trợ"),
    ("weapon '{}' is not supported by Genshin Optimizer",
     "vũ khí '{0}' không được Genshin Optimizer hỗ trợ"),
    ("set {} is not supported by Genshin Optimizer", "bộ {0} không được Genshin Optimizer hỗ trợ"),
    ("'{}' is not supported by Genshin Optimizer", "'{0}' không được Genshin Optimizer hỗ trợ"),
    ("unknown character '{}' (check the Traveler, Wanderer and Manekin names in the config)",
     "không nhận ra nhân vật '{0}' (hãy kiểm tra tên Traveler, Wanderer và Manekin)"),
    ("unknown owner '{}' (check the Traveler, Wanderer and Manekin names in the config)",
     "không nhận ra chủ '{0}' (hãy kiểm tra tên Traveler, Wanderer và Manekin)"),
    ("unknown weapon '{}'", "không nhận ra vũ khí '{0}'"),
    ("unknown artifact '{}'", "không nhận ra thánh di vật '{0}'"),
]
_PAGE = r"(artifacts|weapons|characters)"
RULES = [
    # 'weapons, row 2, column 3 (DullBlade): level not found', tried first
    (re.compile(_PAGE + r", (hàng \d+, cột \d+|.+?) \(([^()]+)\): (.+)", re.S), "{0}, {1} ({2}): {3}"),
    (re.compile(_PAGE + r", (hàng \d+, cột \d+|.+?): (.+)", re.S), "{0}, {1}: {2}"),
    *((re.compile("(.+?)".join(re.escape(part) for part in english.split("{}")), re.S), vietnamese)
      for english, vietnamese in MESSAGES),
]


def text(key: str, language: str, **values) -> str:
    return TEXTS[key][language == "vi"].format(**values)


def translate(message: str, language: str) -> str:
    """A scan message in the window's language. Unknown messages stay as they are."""
    if language != "vi":
        return message
    if message in WORDS:
        return WORDS[message]
    message = re.sub(r"\brow (\d+), column (\d+)", r"hàng \1, cột \2", message)
    for pattern, vietnamese in RULES:
        if found := pattern.fullmatch(message):
            return vietnamese.format(*(translate(part, language) for part in found.groups()))
    return message


def windows_language() -> str:
    """Vietnamese on a Vietnamese Windows, else English."""
    return "vi" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x2A else "en"


def windows_theme() -> str:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return "light" if winreg.QueryValueEx(key, "AppsUseLightTheme")[0] else "dark"
    except OSError:
        return "light"
