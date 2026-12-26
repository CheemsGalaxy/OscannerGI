# Oscanner

[English](#english) | [Tiếng Việt](#tiếng-việt) | [Donate / Ủng hộ](#donate)

<p align="center">
  <img src="assets/window-en.png" alt="Oscanner window, light theme, English" width="380">
  <img src="assets/window-vi.png" alt="Cửa sổ Oscanner, giao diện tối, tiếng Việt" width="380">
</p>

## English

Oscanner scans Genshin Impact artifacts, weapons and characters into GOOD JSON for [Genshin Optimizer](https://frzyc.github.io/genshin-optimizer/).

It uses only screen capture and mouse clicks: no memory reading, packet capture or game files. Automated input may still be against the game's terms of service; use it at your own risk.

[Releases](https://github.com/CheemsGalaxy/OscannerGI/releases) | [Issues](https://github.com/CheemsGalaxy/OscannerGI/issues) | [Discord](https://discord.gg/n7JTT7ssNR) | [YouTube](https://www.youtube.com/@cheemsnogy)

### Features

- Artifacts, weapons and characters in one file, with a minimum star rating for artifacts and unequipped weapons.
- Every equipped weapon is exported with its owner, whatever its rarity. An owner that cannot be right is left empty and reported.
- Talent levels are exported without the constellation bonus, as Genshin Optimizer expects.
- English and Vietnamese window, light and dark theme. Both follow Windows until you choose.
- New characters and items are added from online name lists; the last copy works offline.

### Download

| Package | For |
|---|---|
| `Oscanner-Setup-<version>.exe` | Installer: smaller download, starts faster. Options and results are kept in `Documents\Oscanner`, also after uninstalling. |
| `Oscanner.exe` | One portable file. Options and results are kept next to it. |

Get them from [Releases](https://github.com/CheemsGalaxy/OscannerGI/releases). They are not signed, so Windows may show a warning.

### Scan

1. Set the game to English, mouse and keyboard mode, 16:9 or 16:10, windowed or borderless.
2. Open the bag and clear any filter on the Artifacts and Weapons pages.
3. Start Oscanner and accept the administrator prompt: the game runs as administrator, so the scanner has to as well.
4. Choose what to scan and enter the names of your Traveler, Wanderer and Manekins.
5. Click **Scan** and let go of the mouse. If the game does not come to the front, click it once.
6. When you hear a sound, open the character screen within 3 minutes and let go again.
7. **Open results** shows the JSON file. Import it in Genshin Optimizer's settings.

F12, using the mouse, or switching windows stops the scan and saves what was captured as `..._PARTIAL.json`. Do not import a partial file over your full data.

Results are in `output\`. Things to check by hand are listed in a `.warnings.txt` next to the JSON, with pictures in `output\cards\` that do not show your UID. Every run is logged in `output\last_scan.log`.

Genshin Optimizer does not support Manekin and Manekina, so they are left out. `config.json` and `output\` hold your data: leave them out if you share a portable copy.

### From source

Needs Windows and Python 3.11:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m oscanner
```

- Start it from an administrator terminal, or the game ignores its clicks.
- `scan.bat` scans without the window. Options: `--only artifacts|weapons|characters`, and `--save-cards` to keep a picture of every card.
- `python -m oscanner images <folder>` reads full-window screenshots of the artifact bag.
- `build.bat` builds `Oscanner.exe` and, if Inno Setup 6 is installed, the installer.

### Author, license and credits

| Contact | Link |
|---|---|
| Author | [CheemsGalaxy](https://github.com/CheemsGalaxy) |
| YouTube | [@cheemsnogy](https://www.youtube.com/@cheemsnogy) |
| Discord | [Community server](https://discord.gg/n7JTT7ssNR) |

Released under the [MIT License](LICENSE).

Copyright (c) 2026 CheemsGalaxy.

Screen regions, reference colours and the stat-name map come from [Inventory Kamera](https://github.com/Andrewthe13th/Inventory_Kamera) (MIT); its license is in `licenses/Inventory_Kamera-LICENSE.txt`. Names come from [AnimeGameData](https://gitlab.com/Dimbreath/animegamedata2), and valid keys from [Genshin Optimizer](https://github.com/frzyc/genshin-optimizer) (MIT).

Oscanner is an unofficial fan-made project, not affiliated with HoYoverse.

---

## Tiếng Việt

Oscanner quét thánh di vật, vũ khí và nhân vật Genshin Impact thành file GOOD JSON để nhập vào [Genshin Optimizer](https://frzyc.github.io/genshin-optimizer/).

Tool chỉ chụp màn hình và bấm chuột: không đọc bộ nhớ, không bắt gói tin, không đụng vào file game. Dù vậy, thao tác tự động vẫn có thể vi phạm điều khoản của game; bạn tự chịu rủi ro khi dùng.

[Bản phát hành](https://github.com/CheemsGalaxy/OscannerGI/releases) | [Issues](https://github.com/CheemsGalaxy/OscannerGI/issues) | [Discord](https://discord.gg/n7JTT7ssNR) | [YouTube](https://www.youtube.com/@cheemsnogy)

### Tính năng

- Gộp thánh di vật, vũ khí và nhân vật vào một file, chọn được số sao tối thiểu cho thánh di vật và vũ khí chưa trang bị.
- Vũ khí đang trang bị luôn được xuất kèm tên chủ, bất kể mấy sao. Tên chủ nào chắc chắn sai thì để trống và báo lại.
- Cấp thiên phú xuất ra không tính phần cộng thêm từ cung mệnh, đúng như Genshin Optimizer cần.
- Cửa sổ có tiếng Anh và tiếng Việt, giao diện sáng và tối. Khi bạn chưa chọn thì theo cài đặt của Windows.
- Tự lấy tên nhân vật và vật phẩm mới từ trên mạng; không có mạng thì dùng bản đã lưu.

### Tải xuống

| Gói | Dành cho |
|---|---|
| `Oscanner-Setup-<phiên bản>.exe` | Bộ cài: tải nhẹ hơn, mở nhanh hơn. Tùy chọn và kết quả nằm trong `Documents\Oscanner`, gỡ cài đặt vẫn còn. |
| `Oscanner.exe` | Một file chạy ngay, không cần cài. Tùy chọn và kết quả nằm cạnh file. |

Tải ở mục [Releases](https://github.com/CheemsGalaxy/OscannerGI/releases). File chưa được ký số nên Windows có thể cảnh báo.

### Cách quét

1. Để game ở tiếng Anh, chế độ chuột và bàn phím, tỉ lệ 16:9 hoặc 16:10, dạng cửa sổ hoặc không viền.
2. Mở túi đồ, bỏ hết bộ lọc ở trang Artifacts và Weapons.
3. Mở Oscanner và đồng ý cấp quyền quản trị: game chạy bằng quyền quản trị nên tool cũng phải vậy.
4. Chọn những gì cần quét, nhập tên Traveler, Wanderer và Manekin của bạn.
5. Bấm **Quét** rồi thả chuột ra. Nếu cửa sổ game không tự hiện lên thì bấm vào nó một lần.
6. Khi nghe tiếng báo, mở màn hình nhân vật trong vòng 3 phút rồi lại thả chuột ra.
7. Bấm **Mở kết quả** để thấy file JSON. Nhập file này trong phần cài đặt của Genshin Optimizer.

Nhấn F12, dùng chuột hoặc chuyển cửa sổ sẽ dừng quét; phần đã chụp được lưu thành `..._PARTIAL.json`. Đừng nhập file chưa đủ này đè lên dữ liệu đầy đủ của bạn.

Kết quả nằm trong `output\`. Những chỗ cần tự kiểm tra được ghi trong file `.warnings.txt` cạnh file JSON, kèm ảnh trong `output\cards\` (không lộ UID). Mỗi lần quét đều có log ở `output\last_scan.log`.

Genshin Optimizer không hỗ trợ Manekin và Manekina nên hai nhân vật này không được xuất. `config.json` và `output\` chứa dữ liệu của bạn: đừng gửi kèm khi chia sẻ bản chạy ngay cho người khác.

### Chạy từ mã nguồn

Cần Windows và Python 3.11:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m oscanner
```

- Mở bằng terminal có quyền quản trị, nếu không game sẽ bỏ qua cú bấm chuột.
- `scan.bat` quét không cần cửa sổ. Tùy chọn: `--only artifacts|weapons|characters`, và `--save-cards` để giữ ảnh của mọi thẻ.
- `python -m oscanner images <thư mục>` đọc ảnh chụp toàn cửa sổ của túi thánh di vật.
- `build.bat` tạo `Oscanner.exe`, và tạo thêm bộ cài nếu máy có Inno Setup 6.

### Tác giả, giấy phép và ghi công

| Liên hệ | Link |
|---|---|
| Tác giả | [CheemsGalaxy](https://github.com/CheemsGalaxy) |
| YouTube | [@cheemsnogy](https://www.youtube.com/@cheemsnogy) |
| Discord | [Server cộng đồng](https://discord.gg/n7JTT7ssNR) |

Phát hành theo [MIT License](LICENSE).

Copyright (c) 2026 CheemsGalaxy.

Vùng màn hình, màu tham chiếu và bảng tên chỉ số lấy từ [Inventory Kamera](https://github.com/Andrewthe13th/Inventory_Kamera) (MIT); giấy phép nằm ở `licenses/Inventory_Kamera-LICENSE.txt`. Tên lấy từ [AnimeGameData](https://gitlab.com/Dimbreath/animegamedata2), danh sách khóa hợp lệ lấy từ [Genshin Optimizer](https://github.com/frzyc/genshin-optimizer) (MIT).

Oscanner là dự án do fan làm, không chính thức và không liên kết với HoYoverse.

---

<a name="donate"></a>

<div align="center">

### ☕ Support This Project - Ủng hộ dự án 💌 - Donate:

[![Donate MoMo](https://img.shields.io/badge/Donate-MoMo-pink?style=for-the-badge&logo=momo&logoColor=white)](https://me.momo.vn/chimchimkl28)

<img src="https://api.qrserver.com/v1/create-qr-code/?size=250x250&data=https://me.momo.vn/chimchimkl28" alt="MoMo QR Code" width="180"/>

</div>

[Back to top / Lên đầu trang](#oscanner)
