from django.apps import AppConfig


class SchoolConfig(AppConfig):
    name = 'school'

    def ready(self):
        # Django 5+/Python 3.14 can trip over Context.__copy__ when the test client
        # stores template render context. This compatibility shim keeps the copy
        # behavior working without changing the actual app logic.
        try:
            from django.template import context as template_context

            def _safe_copy(self):
                dup = template_context.Context()
                dup.dicts = list(getattr(self, 'dicts', []))
                return dup

            if not hasattr(template_context.Context, '__copy__') or getattr(template_context.Context.__copy__, '__module__', '') != __name__:
                template_context.Context.__copy__ = _safe_copy
        except Exception:
            pass
