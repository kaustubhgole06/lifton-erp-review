from django.urls import path, re_path

from modules.core.api import Core
from modules.employees.api import Auth, Home, Resource
from modules.employees.catalog import CATALOG, Activity, Catalog, Evidence
from modules.installation.api import Install, References
from modules.modernization.api import RM, Document
from modules.sales.api import File, Sales

urlpatterns = [
    path("api/v1/core/<str:area>", Core.as_view()),
    path("api/v1/core/<str:area>/proof/<str:code>", Core.as_view()),
    path("api/v1/references", References.as_view()),
    path("api/v1/install", Install.as_view()),
    path("api/v1/install/<int:pk>", Install.as_view()),
    path("api/v1/install/<int:pk>/file/<int:file>", Install.as_view()),
    path("api/v1/rm", RM.as_view()),
    path("api/v1/rm/<int:pk>", RM.as_view()),
    path("api/v1/rm/<int:pk>/<str:section>/<int:target>", Document.as_view()),
    path("api/v1/sales", Sales.as_view()),
    path("api/v1/sales/<int:pk>", Sales.as_view()),
    path("api/v1/sales/<int:pk>/<str:kind>/<int:item>", File.as_view()),
    re_path(
        r"^api/v1/masters/(?P<key>"
        + "|".join(CATALOG)
        + r")(?:/(?P<pk>[0-9]{1,18}))?$",
        Catalog.as_view(),
    ),
    re_path(
        r"^api/v1/activity/(?P<key>employees|"
        + "|".join(CATALOG)
        + r")/(?P<pk>[0-9]{1,18})$",
        Activity.as_view(),
    ),
    re_path(
        r"^api/v1/files/(?P<key>employees|lifts|contractors)/(?P<pk>[0-9]{1,18})(?:/(?P<file_id>[0-9]{1,18}))?$",
        Evidence.as_view(),
    ),
    path("api/v1/auth/<str:op>", Auth.as_view()),
    path("api/v1/home", Home.as_view()),
    re_path(
        r"^api/v1/(?P<k>employees|roles|departments|audit)(?:/(?P<pk>[0-9]{1,18}))?$",
        Resource.as_view(),
    ),
]
