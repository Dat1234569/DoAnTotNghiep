# Hệ thống quản lý Phòng khám Chuyên khoa Tai Mũi Họng An Tâm Đà Nẵng

Đồ án tốt nghiệp — xây dựng bằng **Django (Python)** + **MySQL**, theo đúng cấu trúc `app/` + `chatbot/` giống dự án thực tập tham khảo.

> 📄 **Tài liệu phân tích thiết kế đi kèm** (`PhanTich_UseCase_LuongHoatDong.docx`): danh sách tác nhân, use case, đặc tả use case, sơ đồ use case, sơ đồ hoạt động, sơ đồ tuần tự, biểu đồ lớp — **khớp 100%** với code trong repo này (tên lớp, tên hàm, tên bảng đều giống hệt). Dùng tài liệu đó làm cơ sở khi báo cáo, và dùng code này khi demo/chạy thật.

## 1. Công nghệ sử dụng
- **Backend & Frontend:** Django 5.1 (Python) — MVT, giao diện render bằng Django Template
- **Database:** MySQL 8 (qua PyMySQL)
- **Chatbot AI:** Google **Gemini API** (tùy chọn) + bộ luật tư vấn dự phòng
- **Triển khai:** Docker + docker-compose, Gunicorn + WhiteNoise (phục vụ static file khi chạy production)
- **Phân quyền:** 4 vai trò — Admin, Lễ tân, Bác sĩ, Bệnh nhân

## 2. Cấu trúc thư mục
```
clinic-django/
├── manage.py
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── schema.sql                # Schema CSDL tham khảo — import vào MySQL Workbench để vẽ ERD
├── .env.example
├── phongkham/                 # cấu hình project (settings, urls)
├── app/                        # app chính: quản lý phòng khám
│   ├── models.py                # Hồ sơ, lịch khám, đơn thuốc, hóa đơn, nhật ký, thông báo, lịch nghỉ bác sĩ
│   ├── views/                   # logic web chia theo từng nhóm chức năng
│   ├── urls.py                  # ánh xạ đường dẫn web tới hàm xử lý
│   ├── print_views.py            # xem và in chứng từ
│   ├── forms.py
│   ├── scheduling.py            # tạo và kiểm tra khung giờ bác sĩ, kể cả thời gian nghỉ
│   ├── decorators.py            # phân quyền theo vai trò
│   ├── management/commands/seed_data.py
│   └── templates/app/
├── chatbot/                    # app chatbot AI
│   ├── models.py                 # SymptomKB, ChatLog
│   ├── views.py                   # API tư vấn công khai
│   └── utils.py                   # bộ luật tư vấn + tích hợp Gemini
└── static/css/style.css
```

---

### Tra nhanh mã nguồn khi bảo vệ

Mở [app/urls.py](app/urls.py), tìm đường dẫn hoặc tên chức năng, rồi nhấn **Ctrl + Click** vào tên hàm trong VS Code để tới phần xử lý. Ví dụ, đường dẫn `dat-lich/khung-gio/` gọi `booking.public_available_slots`, và hàm tính giờ rảnh nằm trong `app/scheduling.py`.

| Chức năng | File xử lý | Hàm nên tìm khi demo |
| --- | --- | --- |
| Trang chủ, tìm kiếm, danh sách bác sĩ và dịch vụ công khai | [public_pages.py](app/views/public_pages.py) | `home`, `public_search`, `public_doctors` |
| Đặt lịch công khai, lấy khung giờ trống và xem phiếu xác nhận | [booking.py](app/views/booking.py) | `public_booking`, `public_available_slots`, `public_booking_confirmation` |
| Tính giờ rảnh theo ca làm, lịch hẹn và giờ nghỉ | [scheduling.py](app/scheduling.py) | `scheduled_slots`, `available_slots` |
| Bác sĩ báo nghỉ, xem lượt bị ảnh hưởng và chọn giờ thay thế | [doctor_schedule.py](app/views/doctor_schedule.py) | `doctor_schedule`, `doctor_time_off_delete` |
| Lễ tân xác nhận lịch, bác sĩ lưu kết quả khám | [appointments.py](app/views/appointments.py) | `appointment_edit`, `appointment_status_update`, `appointment_exam` |
| Kê đơn và cập nhật tồn kho | [prescriptions.py](app/views/prescriptions.py) | `prescription_create` |
| Quản lý kho thuốc và cảnh báo tồn kho, hạn dùng | [medicine_stock.py](app/views/medicine_stock.py) | `medicine_list`, `medicine_edit`, `_sync_admin_medicine_alerts` |
| Lập hóa đơn, ghi nhận BHYT và xác nhận đã thu tiền | [invoices.py](app/views/invoices.py) | `invoice_create`, `invoice_mark_paid` |
| Liên kết mã đặt lịch, tra cứu lịch sử và xem khoản phải trả | [patient_portal.py](app/views/patient_portal.py) | `patient_claim_booking`, `patient_home` |
| Thông báo đổi giờ, báo lễ tân đã khám xong và nhật ký thao tác | [notifications.py](app/views/notifications.py) | `_restore_pre_link_booking_notifications`, `_notify_reception_exam_completed`, `activity_log` |
| In kết quả khám, đơn thuốc và phiếu thu | [print_views.py](app/print_views.py) | `exam_print`, `prescription_print`, `receipt_print` |
| Quản lý khoa, bác sĩ, hồ sơ bệnh nhân và dịch vụ | [directory.py](app/views/directory.py) | `department_save`, `doctor_edit`, `patient_edit`, `service_edit` |
| Đăng nhập, đăng ký và quản lý tài khoản nhân viên | [accounts.py](app/views/accounts.py) | `login_view`, `register_view`, `staff_create` |
| Bảng điều khiển và báo cáo doanh thu, lượt khám | [reports.py](app/views/reports.py) | `dashboard`, `reports` |
| Trợ lý tư vấn và tra cứu thông tin phòng khám | [chatbot/views.py](chatbot/views.py) | `chat_message` |

Khi cần giải thích thêm, mở [app/forms.py](app/forms.py) để xem kiểm tra dữ liệu, [app/decorators.py](app/decorators.py) để xem phân quyền, [app/models.py](app/models.py) để xem cấu trúc dữ liệu và [app/templates/app/](app/templates/app/) để xem giao diện.

## 3. Cách chạy — LOCAL (không Docker)

```bash
python -m venv venv
venv\Scripts\activate        # Windows
# hoặc: source venv/bin/activate   # macOS/Linux

pip install -r requirements.txt
```

Copy `.env.example` → `.env`, điền `DB_PASSWORD` theo MySQL Workbench/XAMPP của bạn.

```bash
python manage.py migrate
python manage.py seed_data
python manage.py createsuperuser
python manage.py runserver
```

Mở **http://localhost:8000**

---

## 4. Cách chạy — DOCKER (khuyên dùng khi deploy)

Yêu cầu đã cài [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bash
docker compose up --build
```

Lệnh này tự động:
1. Khởi tạo container MySQL 8 riêng (dữ liệu lưu bền trong volume `mysql_data`)
2. Build & chạy Django bằng Gunicorn, tự `migrate` khi container khởi động
3. Mở cổng **8000**

Sau khi container chạy, tạo dữ liệu mẫu + admin (chạy trong container `web`):
```bash
docker compose exec web python manage.py seed_data
docker compose exec web python manage.py createsuperuser
```

Mở **http://localhost:8000**

Muốn đổi mật khẩu DB/SECRET_KEY khi deploy thật: tạo file `.env` cùng cấp `docker-compose.yml` với các biến `DB_PASSWORD`, `SECRET_KEY`, `ALLOWED_HOSTS`, `GEMINI_API_KEY` — compose sẽ tự đọc.

---

## 5. CSDL — MySQL Workbench

Không cần chạy tay `schema.sql` để ứng dụng hoạt động (bước `migrate` ở trên đã tự tạo đầy đủ). File `schema.sql` chỉ để:
- Import vào **MySQL Workbench** → **Database → Reverse Engineer** để vẽ ERD trực quan cho báo cáo
- Đối chiếu với **biểu đồ lớp** trong file Word — mỗi bảng đều có comment ghi rõ tương ứng lớp nào

| Bảng | Lớp trong biểu đồ lớp |
|---|---|
| `auth_user` | User |
| `app_profile` | Profile |
| `app_department` | Department |
| `app_doctor` | Doctor |
| `app_patient` | Patient |
| `app_appointment` | Appointment |
| `app_appointmentactivity` | AppointmentActivity |
| `app_clinicnotification` | ClinicNotification |
| `app_doctortimeoff` | DoctorTimeOff |
| `app_prescription` | Prescription |
| `app_invoice` | Invoice |
| `chatbot_symptomkb` | SymptomKB |
| `chatbot_chatlog` | ChatLog |

---

## 6. Tài khoản đăng nhập
| Vai trò | Tên đăng nhập | Mật khẩu | Cách tạo |
|---|---|---|---|
| 👑 Admin | (do bạn đặt) | (do bạn đặt) | `python manage.py createsuperuser` |
| 🧑‍💼 Lễ tân | `letan` | `letan123` | Có sẵn từ `seed_data` |
| ⚕️ Bác sĩ | `bs.hoa`, `bs.lan`, `bs.duc` | `bacsi123` | Có sẵn từ `seed_data` |
| 🧑 Bệnh nhân | `benhnhan1`, `benhnhan2` | `123456` | Có sẵn, hoặc tự đăng ký |

## 7. Cấu trúc "Nhóm khám"
Vì là phòng khám **chuyên khoa** (không đa khoa), hệ thống chia 3 nhóm khám: **Tai / Mũi / Họng** — quản lý ở trang "Khoa khám" (bảng kỹ thuật vẫn tên `Department`).

## 7b. Các module
- **Trang giới thiệu công khai** (`/`) — không cần đăng nhập: giới thiệu phòng khám, đội ngũ bác sĩ theo từng nhóm khám, hotline/địa chỉ/giờ làm việc
- **Chatbot công khai** (`/tro-ly-ai/`) và **đặt lịch công khai** (`/dat-lich/`) — không yêu cầu đăng nhập. Đặt lịch bắt buộc khai báo triệu chứng, dị ứng, tiền sử bệnh và thuốc đang dùng, sau đó chọn dịch vụ, chuyên khoa, bác sĩ và giờ còn trống. Chatbot ưu tiên gợi ý dịch vụ khám tổng quát theo nhóm triệu chứng; bác sĩ mới quyết định có cần nội soi/thủ thuật hay không. Dịch vụ được lưu vào lượt hẹn và điền sẵn khi lập hóa đơn.
- **Khung giờ bác sĩ** được tạo từ ngày làm việc/giờ làm việc trên hồ sơ bác sĩ, chia theo lượt 30 phút; giờ đã có lịch chưa hủy sẽ không được chọn. Định dạng ngày: `T2,T3,...,T7,CN`; giờ: `08:00 - 17:00`.
- Admin/lễ tân có thể chặn ngày nghỉ hoặc một khoảng giờ nghỉ của bác sĩ tại trang **Lịch làm việc**. Hệ thống loại các khung đó khỏi giờ đặt công khai và không cho chặn khung đang có lịch hẹn. Lễ tân có thể đổi ngày/giờ/bác sĩ trong cửa sổ sửa lịch; hệ thống kiểm tra lịch rảnh trước khi lưu.
- Sau khi gửi yêu cầu công khai, lịch luôn ở trạng thái **Chờ xác nhận** và website tạo phiếu có link riêng để bệnh nhân lưu/in PDF. Lịch chiếm khung giờ đã chọn nhưng chỉ được xác nhận sau khi nhân viên tiếp nhận. Sau khi đăng nhập, bệnh nhân dán link phiếu và nhập đúng số điện thoại đã đặt để liên kết lịch vào tài khoản.
- **Quy trình trạng thái khám**: Lễ tân xác nhận hoặc hủy lịch; bác sĩ không có quyền xác nhận, nhưng có thể hoàn thành lượt khám sau khi cập nhật chẩn đoán/hướng điều trị. Chẩn đoán nhập khi kê đơn cũng được đồng bộ vào hồ sơ lượt khám để bệnh nhân xem cùng lịch sử.
- Form đặt lịch ghi nhận có/không sử dụng BHYT và mã thẻ. Khi tạo hóa đơn, lễ tân đối chiếu thẻ qua hệ thống/đầu mối BHYT chính thức, lưu kết quả và nhập số tiền quỹ xác nhận chi trả; phần mềm ghi lại nhân viên/thời điểm xác minh và trừ đúng khoản đó khỏi tổng chi phí. Không có kết nối xác thực BHYT tự động hoặc tự suy đoán tỷ lệ hưởng.
- **Khu vực bệnh nhân** (`/patient/`) yêu cầu đăng nhập; bệnh nhân tra cứu bằng họ tên, số điện thoại và ngày sinh khớp hồ sơ tài khoản. Chỉ lịch đã liên kết với tài khoản đó mới được hiển thị cùng bác sĩ, chẩn đoán/kết quả, đơn thuốc và hóa đơn; không hiển thị lịch sử của bệnh nhân khác. Hóa đơn QR hiển thị mã QR thanh toán, lễ tân cần đối soát và xác nhận đã nhận tiền.
- **Khu vực quản lý riêng**: nhân viên đăng nhập để quản lý lịch, bệnh nhân, bác sĩ, đơn thuốc, thuốc, dịch vụ, hóa đơn và báo cáo theo quyền hạn.
- **Thông báo và nhắc lịch**: bệnh nhân nhận thông báo về lịch, kết quả và thanh toán; bác sĩ nhận thông báo khi lịch được xác nhận. Admin nhận thông báo khi có lịch mới, lịch bị hủy/đổi, lịch nghỉ hoặc lịch làm việc bác sĩ thay đổi, tài khoản nhân viên/bác sĩ được thêm hoặc xóa, và thuốc xuống ngưỡng tồn kho (≤ 5) hoặc sắp/đã hết hạn. Cảnh báo tồn kho/hạn dùng được đồng bộ khi admin mở tổng quan, báo cáo hoặc kho thuốc; hệ thống hiện chưa có tác vụ nền định kỳ. Khi bệnh nhân mở khu vực tài khoản, hệ thống tạo nhắc lịch cho lịch đã xác nhận trong vòng 24 giờ. Không gửi email/SMS và không cần tích hợp dịch vụ bên ngoài.
- **Nhật ký hoạt động**: Admin xem người thực hiện, thời điểm và chi tiết thao tác liên quan đến lịch khám và lịch làm việc bác sĩ.
- **Kho thuốc**: Admin quản lý danh mục thuốc (tên, loại, tồn kho, đơn vị, giá, NSX, hạn dùng). Khi bác sĩ kê đơn, chọn thuốc từ kho — hệ thống lưu giá tại thời điểm kê và trừ tồn kho. Khi lễ tân tạo hóa đơn theo lượt khám, tiền thuốc được cộng vào chi phí khám/dịch vụ và hiển thị thành từng khoản trong tổng hóa đơn.
- **Danh mục Tai – Mũi – Họng mẫu**: migration `0010_seed_ent_catalog` bổ sung dịch vụ chẩn đoán và một số tên thuốc tham khảo. Giá dịch vụ/thuốc để 0 (hiển thị là chưa cập nhật), thuốc có tồn kho 0 và không thể chọn kê đơn cho đến khi admin nhập tồn kho thực tế; nhà sản xuất và hạn dùng để trống. Danh mục cần được phòng khám xác minh trước khi dùng vận hành.
- **Dịch vụ & Bảng giá**: Admin quản lý danh mục dịch vụ khám theo từng nhóm khám kèm giá; bệnh nhân chọn dịch vụ khi đặt lịch và hệ thống lưu lựa chọn vào lượt hẹn, lễ tân có thể dùng dịch vụ đó để điền giá khi tạo hóa đơn.
- **Báo cáo thống kê**: biểu đồ lượt khám/doanh thu theo tháng; lọc khoảng ngày để xem lượt khám, hoàn thành/hủy, doanh thu đã thanh toán, hóa đơn chưa trả, dịch vụ/bác sĩ có lượt khám và thuốc tồn kho thấp.

## 8. Chatbot AI — Gemini
Mặc định dùng bộ luật đối chiếu từ khóa triệu chứng TMH (không cần key). Muốn bật Gemini thật: lấy key tại https://aistudio.google.com/apikey, điền `GEMINI_API_KEY` vào `.env`.

Lưu ý: Gemini không tự tìm kiếm internet khi trả lời — dựa vào kiến thức huấn luyện sẵn, đủ dùng cho tư vấn sức khỏe phổ thông.

## 9. Phân quyền
| Chức năng | Admin | Lễ tân | Bác sĩ | Bệnh nhân |
|---|:---:|:---:|:---:|:---:|
| Trang giới thiệu công khai | ✅ | ✅ | ✅ | ✅ (không cần đăng nhập) |
| Tổng quan | ✅ | ✅ | ✅ (số liệu của mình) | ❌ |
| Khoa khám | ✅ | 👁 | 👁 | ❌ |
| Bác sĩ (+ tài khoản) | ✅ | 👁 | 👁 | ❌ |
| Bệnh nhân / hồ sơ bệnh án | ✅ | ✅ | ✅ Sửa hồ sơ | ✅ (chỉ hồ sơ của mình) |
| Lịch khám | ✅ | ✅ | ✅ (lịch của mình) | ✅ (xem lịch sử khi đăng nhập) |
| Đơn thuốc | ✅ | 👁 | ✅ Tạo đơn | 👁 (chỉ đơn của mình) |
| Kho thuốc | ✅ | ❌ | 👁 | ❌ |
| Dịch vụ & Bảng giá | ✅ | 👁 | ❌ | ❌ |
| Hóa đơn | ✅ | ✅ | ❌ | 👁 (chỉ hóa đơn của mình) |
| Báo cáo thống kê | ✅ | ❌ | ❌ | ❌ |
| Tài khoản nhân viên | ✅ | ❌ | ❌ | ❌ |
| Chat AI tư vấn | ✅ | ✅ | ✅ | ✅ (trang công khai, không cần đăng nhập) |

---

## 10. Đẩy lên GitHub

```bash
git init
git add .
git commit -m "Initial commit: Hệ thống quản lý phòng khám TMH An Tâm Đà Nẵng"
git branch -M main
git remote add origin https://github.com/<ten-tai-khoan>/<ten-repo>.git
git push -u origin main
```

`.gitignore` đã loại trừ sẵn `venv/`, `.env`, `__pycache__/`, `staticfiles/` — **không** commit nhầm mật khẩu hay file rác.

## 11. Deploy lên server riêng (VPS)

Gợi ý nhanh nếu server đã cài Docker:
```bash
git clone https://github.com/<ten-tai-khoan>/<ten-repo>.git
cd <ten-repo>
cp .env.example .env   # sửa lại SECRET_KEY, DB_PASSWORD, ALLOWED_HOSTS=domain-cua-ban
docker compose up -d --build
docker compose exec web python manage.py seed_data
docker compose exec web python manage.py createsuperuser
```

Sau đó đặt **Nginx** làm reverse proxy trỏ về cổng 8000, và dùng **Certbot** để có HTTPS miễn phí — bước này tùy nhà cung cấp VPS (DigitalOcean, Vultr, AWS Lightsail...), có thể hỏi thêm khi bạn thuê server cụ thể.

## 12. Lưu ý cho báo cáo đồ án
- Mật khẩu được Django **băm (hash)** tự động.
- Chatbot chỉ tư vấn/chẩn đoán **sơ bộ**, không thay thế bác sĩ.
- Khi deploy thật: đặt `DEBUG=False`, `ALLOWED_HOSTS` đúng domain, `SECRET_KEY` ngẫu nhiên mạnh, bật HTTPS.
