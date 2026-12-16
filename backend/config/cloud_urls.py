from django.db import DatabaseError, connection
from django.http import HttpResponse
from django.urls import path

from .urls import urlpatterns as api


def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return HttpResponse(status=503)
    return HttpResponse("ok", content_type="text/plain")


urlpatterns = [path("healthz", health), *api]
