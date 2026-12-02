from django.urls import path
from . import print_views
from .views import (
    accounts, appointments, booking, directory, doctor_schedule, invoices, medicine_stock,
    notifications, patient_portal, payments, prescriptions, public_pages, reports,
)

urlpatterns = [
    path("", public_pages.home, name="home"),
    path("login/", accounts.login_view, name="login"),
    path("register/", accounts.register_view, name="register"),
    path("logout/", accounts.logout_view, name="logout"),

    # Các trang công khai của website
    path("gioi-thieu/", public_pages.about, name="about"),
    path("dich-vu/", public_pages.public_services, name="public_services"),
    path("bac-si/", public_pages.public_doctors, name="public_doctors"),
    path("danh-gia/", public_pages.reviews, name="reviews"),
    path("tin-tuc/", public_pages.news, name="news"),
    path("lien-he/", public_pages.contact, name="contact"),
    path("dat-lich/", booking.public_booking, name="public_booking"),
    path("dat-lich/khung-gio/", booking.public_available_slots, name="public_available_slots"),
    path("dat-lich/xac-nhan/<uuid:public_reference>/", booking.public_booking_confirmation, name="public_booking_confirmation"),
    path("tro-ly-ai/", public_pages.public_chat, name="public_chat"),
    path("tim-kiem/", public_pages.public_search, name="public_search"),

    path("dashboard/", reports.dashboard, name="dashboard"),
    path("notifications/", notifications.notification_list, name="notification_list"),
    path("activity-log/", notifications.activity_log, name="activity_log"),
    path("patient/", patient_portal.patient_home, name="patient_home"),
    path("patient/profile/save/", patient_portal.patient_profile_save, name="patient_profile_save"),
    path("patient/book/", patient_portal.patient_book_appointment, name="patient_book_appointment"),
    path("patient/claim-booking/", patient_portal.patient_claim_booking, name="patient_claim_booking"),

    path("departments/", directory.department_list, name="department_list"),
    path("departments/save/", directory.department_save, name="department_save"),
    path("departments/<int:pk>/save/", directory.department_save, name="department_save_edit"),
    path("departments/<int:pk>/delete/", directory.department_delete, name="department_delete"),

    path("doctors/", directory.doctor_list, name="doctor_list"),
    path("doctors/create/", directory.doctor_create, name="doctor_create"),
    path("doctors/<int:pk>/edit/", directory.doctor_edit, name="doctor_edit"),
    path("doctors/<int:pk>/delete/", directory.doctor_delete, name="doctor_delete"),
    path("doctor-schedule/", doctor_schedule.doctor_schedule, name="doctor_schedule"),
    path("doctor-schedule/<int:pk>/delete/", doctor_schedule.doctor_time_off_delete, name="doctor_time_off_delete"),

    path("patients/", directory.patient_list, name="patient_list"),
    path("patients/create/", directory.patient_create, name="patient_create"),
    path("patients/<int:pk>/edit/", directory.patient_edit, name="patient_edit"),
    path("patients/<int:pk>/delete/", directory.patient_delete, name="patient_delete"),

    path("appointments/", appointments.appointment_list, name="appointment_list"),
    path("appointments/create/", appointments.appointment_create, name="appointment_create"),
    path("appointments/<int:pk>/edit/", appointments.appointment_edit, name="appointment_edit"),
    path("appointments/<int:pk>/status/", appointments.appointment_status_update, name="appointment_status_update"),
    path("appointments/<int:pk>/exam/", appointments.appointment_exam, name="appointment_exam"),
    path("appointments/<int:pk>/print/", print_views.exam_print, name="exam_print"),
    path("appointments/<int:pk>/delete/", appointments.appointment_delete, name="appointment_delete"),

    path("prescriptions/", prescriptions.prescription_list, name="prescription_list"),
    path("prescriptions/create/", prescriptions.prescription_create, name="prescription_create"),
    path("prescriptions/<int:pk>/print/", print_views.prescription_print, name="prescription_print"),
    path("prescriptions/<int:pk>/delete/", prescriptions.prescription_delete, name="prescription_delete"),

    path("medicines/", medicine_stock.medicine_list, name="medicine_list"),
    path("medicines/create/", medicine_stock.medicine_create, name="medicine_create"),
    path("medicines/<int:pk>/edit/", medicine_stock.medicine_edit, name="medicine_edit"),
    path("medicines/<int:pk>/delete/", medicine_stock.medicine_delete, name="medicine_delete"),

    path("services/", directory.service_list, name="service_list"),
    path("services/create/", directory.service_create, name="service_create"),
    path("services/<int:pk>/edit/", directory.service_edit, name="service_edit"),
    path("services/<int:pk>/delete/", directory.service_delete, name="service_delete"),

    path("reports/", reports.reports, name="reports"),

    path("invoices/", invoices.invoice_list, name="invoice_list"),
    path("webhooks/sepay/", payments.sepay_webhook, name="sepay_webhook"),
    path("invoices/create/", invoices.invoice_create, name="invoice_create"),
    path("invoices/<int:pk>/paid/", invoices.invoice_mark_paid, name="invoice_mark_paid"),
    path("invoices/<int:pk>/receipt/", print_views.receipt_print, name="receipt_print"),
    path("invoices/<int:pk>/delete/", invoices.invoice_delete, name="invoice_delete"),

    path("staff/", accounts.staff_list, name="staff_list"),
    path("staff/create/", accounts.staff_create, name="staff_create"),
    path("staff/<int:pk>/delete/", accounts.staff_delete, name="staff_delete"),
]
