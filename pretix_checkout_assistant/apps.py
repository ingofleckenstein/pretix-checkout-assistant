from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class CheckoutAssistantApp(AppConfig):
    name = "pretix_checkout_assistant"
    verbose_name = _("Selbstsein Booking Assistant")

    class PretixPluginMeta:
        name = _("Selbstsein Booking Assistant")
        author = "Spotstone UG"
        version = "0.0.5.dev0"
        visible = True
        category = "FEATURE"
        description = _("Clear ticket selection and a direct checkout with a Selbstsein account or as a guest.")

    def ready(self):
        from . import signals  # noqa: F401
        from . import booking_signals  # noqa: F401
