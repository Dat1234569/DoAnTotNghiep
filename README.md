# Phòng khám Tai Mũi Họng An Tâm Đà Nẵng

Đồ án quản lý phòng khám chuyên khoa, xây dựng bằng **Django** và **MySQL**. Hệ thống kết nối bệnh nhân, lễ tân, bác sĩ và quản trị viên trong cùng một quy trình, từ lúc chọn giờ khám đến khi phát hành phiếu thu.

<img src="static/images/clinic/consultation.jpg" alt="Ảnh minh họa tư vấn Tai Mũi Họng tại phòng khám An Tâm" width="760">

[Chức năng](#chức-năng) · [Chạy trên Windows](#chạy-trên-windows) · [Thanh toán SePay](#thanh-toán-tự-động-qua-sepay-live) · [Tra mã nguồn](#tra-nhanh-mã-nguồn) · [Kịch bản demo](#kiểm-thử-và-trình-diễn)

## Luồng một lượt khám

```mermaid
flowchart LR
    A["Bệnh nhân chọn giờ còn trống"] --> B["Gửi lịch và nhận mã liên kết"]
    B --> C["Lễ tân xác nhận"]
    C --> D["Bác sĩ khám và kê đơn nếu cần"]
    D --> E["Lễ tân lập hóa đơn"]
    E --> F{"Phương thức thanh toán"}
    F -->|"Tiền mặt"| G["Lễ tân xác nhận đã thu"]
    F -->|"QR có cấu hình SePay"| H["Webhook xác minh giao dịch"]
    F -->|"QR đối soát thủ công"| G
    G --> I["Đã thanh toán và in phiếu thu"]
    H --> I
```

## Chức năng

| Khu vực | Chức năng |
| --- | --- |
| **Website công khai** | Trang chủ, giới thiệu, dịch vụ, bác sĩ, tin tức, đánh giá, liên hệ và tìm kiếm. Khách có thể đặt lịch trực tuyến mà không cần đăng nhập. |
| **Đặt lịch** | Chọn khoa, dịch vụ, bác sĩ và giờ còn trống. Hệ thống chia ca làm thành lượt 30 phút, lọc giờ nghỉ và giờ đã đặt, rồi kiểm tra lại khi lưu. Lịch chờ xác nhận đã giữ chỗ. |
| **Đổi lịch khi bác sĩ nghỉ** | Lễ tân xem các lượt bị ảnh hưởng, chọn giờ thay thế và lưu lịch nghỉ cùng các lượt đã đổi. Người có tài khoản nhận thông báo giờ cũ và giờ mới. |
| **Khám và kê đơn** | Bác sĩ nhập kết quả lâm sàng, chẩn đoán, hướng điều trị và lời dặn. Khi lưu hoàn thành, lễ tân nhận thông báo. Đơn thuốc ghi liều dùng, cách dùng và đơn giá tại thời điểm kê, đồng thời cập nhật tồn kho. |
| **Hóa đơn và BHYT** | Tính tiền dịch vụ, thuốc và phần BHYT đã được lễ tân đối chiếu. Có thể bổ sung mã BHYT tại quầy. Hỗ trợ tiền mặt, chuyển khoản QR, xác nhận thủ công và xác nhận tự động bằng webhook SePay khi được cấu hình. |
| **Chứng từ** | In hoặc lưu PDF cho phiếu tiếp nhận đặt lịch, kết quả khám, đơn thuốc và phiếu thu. Phiếu thu xuất hiện sau khi xác nhận thanh toán. |
| **Khu vực bệnh nhân** | Liên kết lịch bằng mã ngắn hoặc đường dẫn xác nhận kèm số điện thoại. Xem lượt khám hôm nay, khoản chưa trả, thông báo, hồ sơ cá nhân và lịch sử sau khi xác minh. Mã ngắn hoạt động trên trình duyệt đã mở phiếu xác nhận. |
| **Trợ lý AI** | Tra cứu dịch vụ, lịch làm việc và giờ trống thực tế theo bác sĩ và ngày. Dẫn vào biểu mẫu đặt lịch. Với câu hỏi triệu chứng, chatbot hỗ trợ hướng dẫn ban đầu bằng Gemini và có bộ quy tắc dự phòng. |
| **Quản trị** | Quản lý khoa, bác sĩ, bệnh nhân, nhân viên, dịch vụ và kho thuốc. Xem cảnh báo tồn kho hoặc hạn dùng, báo cáo và nhật ký thao tác. |

### Vai trò

| Vai trò | Nghiệp vụ chính |
| --- | --- |
| **Quản trị viên** | Quản lý tài khoản, danh mục, kho thuốc, báo cáo và nhật ký. |
| **Lễ tân** | Tiếp nhận và xác nhận lịch, khai báo lịch nghỉ và dời lịch. Lập hóa đơn, ghi nhận BHYT và xác nhận thanh toán. |
| **Bác sĩ** | Xem lượt được phân công, nhập kết quả khám, kê đơn và in chứng từ liên quan. Trang tổng quan của bác sĩ ẩn doanh thu. |
| **Bệnh nhân** | Đặt và liên kết lịch, theo dõi khám và thanh toán, xem lịch sử và in chứng từ của mình. |

### Một số quy tắc nghiệp vụ

- **Giữ chỗ ngay khi đặt thành công.** Mỗi giờ thuộc về một bác sĩ và ngày cụ thể. Đặt lịch công khai kiểm tra lại giờ trống trong giao dịch trước khi lưu. Lịch **Đã hủy** hoặc **Không đến** không giữ chỗ.
- **Đổi lịch và lưu lịch nghỉ cùng nhau.** Lễ tân xem các lượt bị ảnh hưởng rồi chọn giờ trống cho từng bệnh nhân. Nếu giờ thay thế vừa có người khác đặt, hệ thống yêu cầu chọn lại trước khi lưu.
- **Tra cứu lịch sử và thanh toán có điều kiện riêng.** Lượt khám hôm nay và khoản chưa trả hiển thị trong khu vực bệnh nhân. Lịch sử, đơn thuốc cũ và hóa đơn đã trả mở sau bước xác minh hồ sơ.
- **Tiền bệnh nhân trả** bằng tiền dịch vụ cộng tiền thuốc chưa tính hóa đơn, sau đó trừ phần BHYT đã được ghi nhận. Lễ tân đối chiếu BHYT. Hệ thống lưu kết quả đối chiếu và số tiền được nhập.

## Công nghệ và cấu trúc

| Thành phần | Công nghệ |
| --- | --- |
| Xử lý nghiệp vụ | Python 3.12, Django 5.1, Django ORM |
| Cơ sở dữ liệu | MySQL 8, PyMySQL, Django migrations |
| Giao diện | Django Templates, CSS, JavaScript |
| Tài nguyên tĩnh | Django Staticfiles, WhiteNoise |
| Tích hợp | Gemini cho tư vấn sơ bộ, SePay cho đối chiếu chuyển khoản, ngrok cho webhook khi chạy local |
| Kiểm thử | Django TestCase và test client |

```text
clinic-django/
├── manage.py
├── phongkham/             # Cấu hình Django và URL cấp dự án
├── app/
│   ├── views/              # Xử lý từng nhóm nghiệp vụ
│   ├── templates/app/      # Giao diện trang công khai và nội bộ
│   ├── models.py           # Cấu trúc dữ liệu
│   ├── forms.py            # Kiểm tra dữ liệu nhập
│   ├── scheduling.py       # Tính giờ trống và xử lý lịch nghỉ
│   ├── print_views.py      # Kiểm tra quyền và mở chứng từ
│   ├── migrations/        # Phiên bản cấu trúc MySQL và danh mục ban đầu
│   └── management/        # Lệnh quản lý gồm seed_data
├── chatbot/               # Hội thoại, tra giờ rảnh và Gemini
├── static/                # CSS và ảnh
├── ngrok-sepay.yml        # Giới hạn đường dẫn webhook qua ngrok
├── requirements.txt
└── schema.sql
```

## Chạy trên Windows

Yêu cầu **Python 3.12**, **MySQL 8** đang chạy và một cơ sở dữ liệu trống nếu đây là lần cài đầu tiên. Trong MySQL Workbench hoặc MySQL Shell ở chế độ SQL, có thể tạo cơ sở dữ liệu bằng lệnh sau.

```sql
CREATE DATABASE IF NOT EXISTS clinic_db CHARACTER SET utf8mb4;
```

Mở PowerShell tại thư mục dự án để tạo môi trường ảo và cài thư viện.

```powershell
py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Tạo file `.env` cùng cấp với `manage.py` và thay các giá trị mẫu theo máy của bạn.

```dotenv
SECRET_KEY=<khóa-ngẫu-nhiên-của-Django>
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1
DB_NAME=clinic_db
DB_USER=root
DB_PASSWORD=<mật-khẩu-MySQL>
DB_HOST=127.0.0.1
DB_PORT=3306
GEMINI_API_KEY=
```

Tạo khóa Django bằng lệnh dưới đây. `.env` đã được Git bỏ qua.

```powershell
.\venv\Scripts\python.exe -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Các lệnh sau áp dụng migrations, tạo quản trị viên và khởi động máy chủ.

```powershell
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py createsuperuser
.\venv\Scripts\python.exe manage.py collectstatic --noinput
.\venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Mở `http://127.0.0.1:8000/` để xem website hoặc `http://127.0.0.1:8000/admin/` để vào Django Admin. Django dùng migrations để tạo cơ sở dữ liệu. [schema.sql](schema.sql) dùng làm tài liệu tham khảo khi xem mô hình dữ liệu.

Các lệnh trên gọi trực tiếp Python trong `venv`. Bạn có thể dùng chúng từ PowerShell mà không cần kích hoạt môi trường ảo.

### Dữ liệu để demo

Migration `0010` tạo sẵn danh mục Tai, Mũi, Họng và một số dịch vụ, thuốc. Giá và tồn kho của các mục do migration tạo cần được cập nhật trước khi demo kê đơn hoặc lập hóa đơn. Sau khi đăng nhập quản trị, bạn có thể tạo lễ tân trong **Nhân viên**, tạo bác sĩ và khai báo ngày giờ làm việc trong **Bác sĩ**, rồi bổ sung giá dịch vụ và tồn kho.

Lệnh [seed_data](app/management/commands/seed_data.py) tạo dữ liệu minh họa khi bảng khoa còn trống. Sau khi chạy đầy đủ migrations, bảng khoa thường đã có dữ liệu từ migration `0010`, nên lệnh có thể báo bỏ qua và tài khoản mẫu sẽ không được tạo. Với cơ sở dữ liệu hiện có, dùng các tài khoản bạn đã tạo.

Trên cơ sở dữ liệu mới, kiểm tra trước buổi demo rằng bạn có **một tài khoản lễ tân, một bác sĩ có ca làm việc, một tài khoản bệnh nhân, một dịch vụ có giá và một thuốc có tồn kho**. Bệnh nhân đăng ký qua website. Hãy nhập ngày sinh và số điện thoại ở hồ sơ nếu muốn trình diễn tra cứu lịch sử.

## Trợ lý AI

Chatbot tra cứu các câu hỏi về bác sĩ, dịch vụ và giờ còn trống từ dữ liệu phòng khám. Ví dụ, hỏi **“Ngày mai bác sĩ Hòa còn trống lúc nào?”** khi hồ sơ bác sĩ đã có trong hệ thống. Kết quả dùng cùng hàm `available_slots` với trang đặt lịch.

Điền `GEMINI_API_KEY` nếu muốn bật phản hồi Gemini cho câu hỏi triệu chứng. Khi Gemini không trả lời, hệ thống dùng bộ quy tắc dự phòng. Nếu dùng cơ sở dữ liệu mới và muốn có từ khóa tư vấn minh họa, có thể thêm bản ghi **SymptomKB** qua Django Admin. Chẩn đoán và kê đơn được thực hiện trong luồng khám của bác sĩ.

## Thanh toán tự động qua SePay Live

Phần này là tùy chọn khi chạy local. Nếu chưa cấu hình SePay, lễ tân vẫn có thể xác nhận thanh toán thủ công.

1. Cài ngrok, mở lại PowerShell và nhập Authtoken trực tiếp trên máy. Sau đó chạy tunnel từ thư mục dự án. [Cài ngrok trên Windows](https://ngrok.com/download/windows)

   ```powershell
   ngrok config add-authtoken "<authtoken-ngrok>"
   ngrok config check
   ngrok http 8000 --traffic-policy-file .\ngrok-sepay.yml
   ```

2. Lấy địa chỉ HTTPS ở dòng **Forwarding**. Trong SePay Live, tạo webhook gửi đến `https://<tên-miền-ngrok>/webhooks/sepay/`. Chọn **Tiền vào**, định dạng **JSON**, tài khoản nhận tiền đã liên kết và xác thực **HMAC-SHA256**. [Tạo webhook trên SePay](https://developer.sepay.vn/vi/sepay-webhooks/tao-webhook)
3. Thêm các biến dưới đây vào `.env`, cập nhật `ALLOWED_HOSTS` và khởi động lại Django. Giữ ngrok và Django cùng chạy khi nhận webhook.

   ```dotenv
   DEBUG=False
   ALLOWED_HOSTS=localhost,127.0.0.1,<tên-miền-ngrok>
   SEPAY_BANK_CODE=TPBank
   SEPAY_BANK_ACCOUNT=<số-tài-khoản-thụ-hưởng>
   SEPAY_WEBHOOK_SECRET=<secret-key-HMAC-của-webhook>
   ```

File [ngrok-sepay.yml](ngrok-sepay.yml) chỉ chuyển tiếp yêu cầu `POST /webhooks/sepay/`. Người dùng vẫn mở website bằng địa chỉ local. **Gửi thử** trên SePay kiểm tra đường truyền, còn giao dịch thật phải khớp tài khoản, mã và số tiền trên QR của hóa đơn thì hệ thống mới đánh dấu **Đã thanh toán**. Webhook gửi lại cùng giao dịch không làm ghi nhận thanh toán hai lần.

Nếu tên miền ở dòng **Forwarding** thay đổi, cập nhật URL webhook trên SePay và mục `ALLOWED_HOSTS` trong `.env`, sau đó khởi động lại Django. Khi tunnel ngừng chạy, lễ tân có thể đối soát giao dịch và xác nhận thanh toán thủ công.

## Tra nhanh mã nguồn

| Muốn xem | File và hàm chính |
| --- | --- |
| Đường dẫn web và hàm xử lý | [app/urls.py](app/urls.py) |
| Chia giờ và lọc giờ còn trống | [app/scheduling.py](app/scheduling.py) · `scheduled_slots`, `available_slots` |
| Đặt lịch và kiểm tra trùng trước khi lưu | [app/views/booking.py](app/views/booking.py) · `public_booking`, `public_available_slots` |
| Bác sĩ báo nghỉ và dời lịch | [app/views/doctor_schedule.py](app/views/doctor_schedule.py) · `doctor_schedule` |
| Xác nhận lịch, cập nhật kết quả khám | [app/views/appointments.py](app/views/appointments.py) · `appointment_edit`, `appointment_exam` |
| Kê đơn và trừ tồn kho | [app/views/prescriptions.py](app/views/prescriptions.py) · `prescription_create` |
| Hóa đơn, BHYT và ghi nhận đã thu tiền | [app/views/invoices.py](app/views/invoices.py) · `invoice_create`, `invoice_mark_paid` |
| Mã QR và webhook SePay | [app/views/payments.py](app/views/payments.py) · `sepay_qr_url`, `sepay_webhook` |
| Liên kết mã và tra cứu lịch sử | [app/views/patient_portal.py](app/views/patient_portal.py) · `patient_claim_booking`, `patient_home` |
| Thông báo và nhật ký | [app/views/notifications.py](app/views/notifications.py) · `notification_list`, `activity_log` |
| In kết quả, đơn thuốc và phiếu thu | [app/print_views.py](app/print_views.py) · `exam_print`, `prescription_print`, `receipt_print` |
| Nhận câu hỏi chatbot | [chatbot/views.py](chatbot/views.py) · `chat_message` |
| Gemini và bộ quy tắc dự phòng | [chatbot/utils.py](chatbot/utils.py) · `gemini_reply`, `rule_based_reply` |
| Chatbot tra giờ rảnh | [chatbot/availability.py](chatbot/availability.py) · `clinic_availability` |
| Giao diện trang chủ | [home.html](app/templates/app/home.html) · [landing.css](static/css/landing.css) |

## Kiểm thử và trình diễn

```powershell
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py test
```

Bộ test kiểm tra đặt lịch, dời lịch, phân quyền, kê đơn, BHYT, chứng từ, chatbot và webhook thanh toán. Django tạo cơ sở dữ liệu test riêng bằng tài khoản MySQL đã cấu hình.

### Kịch bản bảo vệ đồ án

| Bước | Thao tác | Kết quả cần chỉ trên màn hình |
| --- | --- | --- |
| **1. Đặt lịch** | Chọn bác sĩ, ngày khám và một giờ đang trống trên `/dat-lich/`. | Phiếu tiếp nhận có mã lịch và trạng thái chờ xác nhận. Cửa sổ khác chọn cùng bác sĩ và ngày sẽ thấy giờ vừa đặt đã được giữ. |
| **2. Tiếp nhận** | Đăng nhập lễ tân, vào `/appointments/` và xác nhận lượt vừa đặt. | Trạng thái chuyển sang **Đã xác nhận**. Nếu demo bác sĩ bận, mở `/doctor-schedule/` để xem lượt bị ảnh hưởng và chọn giờ mới. |
| **3. Khám và kê đơn** | Mở lượt bằng tài khoản bác sĩ được phân công. Lưu kết quả, đánh dấu hoàn thành và kê đơn nếu cần. | Lễ tân nhận thông báo. Có thể mở bản in kết quả và đơn thuốc. Thuốc đã kê được trừ trong kho. |
| **4. Hóa đơn** | Mở `/invoices/`, chọn đúng lượt khám và kiểm tra các khoản. | Hóa đơn hiển thị tiền khám, thuốc, phần BHYT đã ghi nhận và số tiền bệnh nhân phải trả. |
| **5. Thanh toán và phiếu thu** | Xác nhận đã nhận tiền thủ công hoặc dùng QR riêng nếu đã cấu hình SePay. | Hóa đơn chuyển sang **Đã thanh toán** và xuất hiện nút **In phiếu thu**. Chức năng **Gửi thử** của SePay chỉ kiểm tra đường truyền. |
| **6. Kiểm tra từ phía bệnh nhân** | Đăng nhập bằng tài khoản đã liên kết cùng mã lượt. Mở khu vực bệnh nhân và xác minh hồ sơ để tra cứu. | Bệnh nhân thấy thông tin lượt khám, thông báo và chứng từ được phép xem. |

Khi được hỏi về giờ rảnh, mở lần lượt `scheduled_slots`, `available_slots` và `public_booking`. Ba hàm tương ứng với **chia giờ làm**, **lọc giờ không còn trống** và **kiểm tra lại trước khi lưu lịch**.

### Lỗi thường gặp khi chạy local

| Hiện tượng | Kiểm tra |
| --- | --- |
| Django không kết nối được MySQL | Kiểm tra dịch vụ MySQL đã chạy, tên database và các dòng `DB_*` trong `.env`. |
| CSS hoặc ảnh thiếu khi `DEBUG=False` | Chạy lại `collectstatic --noinput`, khởi động lại Django và tải lại trang. |
| Không có giờ trống để đặt | Kiểm tra ngày làm việc và khung giờ đã khai báo cho bác sĩ, lịch nghỉ và các lượt đã giữ chỗ. |
| Mã ngắn không liên kết được ở trình duyệt khác | Dán đường dẫn xác nhận đầy đủ và nhập số điện thoại đã dùng khi đặt lịch. |
| Gemini trả `503` hoặc hết thời gian chờ | Chatbot có thể dùng bộ quy tắc dự phòng. Câu hỏi giờ rảnh vẫn tra trực tiếp từ lịch phòng khám. |
| SePay chưa cập nhật hóa đơn | Kiểm tra ngrok và Django đang chạy, URL webhook, khóa HMAC, tài khoản nhận, số tiền và nội dung chuyển khoản. Xem **Lịch sử gửi** trên SePay để biết trạng thái webhook. |
