from django.http import HttpResponse
from django.views.decorators.http import require_GET

@require_GET
def index(request):
    """Simple placeholder for the Schools app index."""
    return HttpResponse("<h1>Schools</h1><p>School management landing page (placeholder).</p>")

@require_GET
def payment_config(request):
    """Placeholder view for school payment configuration."""
    return HttpResponse("<h1>Payment Configuration</h1><p>Configure school payment details here.</p>")
