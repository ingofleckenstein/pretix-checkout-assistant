from django.urls import re_path
from .booking_settings import BookingSettingsView

urlpatterns = [
    re_path(r'^control/event/(?P<organizer>[^/]+)/(?P<event>[^/]+)/checkout-assistant/layout/$',
            BookingSettingsView.as_view(), name='booking_settings'),
]
