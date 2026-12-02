from .utils import get_role


def user_role(request):
    role = get_role(request.user) if request.user.is_authenticated else None
    unread_notifications = 0
    if request.user.is_authenticated:
        from .models import ClinicNotification

        unread_notifications = ClinicNotification.objects.filter(
            recipient=request.user,
            read_at__isnull=True,
        ).count()
    return {
        "current_role": role,
        "unread_notifications": unread_notifications,
    }
