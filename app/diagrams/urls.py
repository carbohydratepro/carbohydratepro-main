"""作図画面と図面操作のルーティング。"""

from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="workspace_list"),
    path("new/", views.editor, name="workspace_new"),
    path("<uuid:uid>/", views.editor, name="workspace_edit"),
    path("session/", views.session, name="workspace_session"),
    path("create/", views.create, name="workspace_create"),
    path("import/", views.import_file, name="workspace_import"),
    path("import/confirm/", views.import_file, {"confirm": True}, name="workspace_import_confirm"),
    path("<uuid:uid>/<str:action>/", views.change, name="workspace_change"),
]
