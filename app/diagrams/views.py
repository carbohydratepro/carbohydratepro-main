"""作図データの要求・応答と所有者確認。"""

import logging
from collections.abc import Callable
from functools import wraps
from typing import Concatenate
from uuid import UUID

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import RequestDataTooBig
from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from app.deletion import archive_and_delete
from app.life.history import remember
from project.request_types import signed_in_user

from .models import Diagram
from .services import allow_import, create_diagram, expand_changes, lock_owner
from .validation import MAX_BYTES, Invalid, check_title, decode, require, validate


def error(message: str, status: int) -> JsonResponse:
    """画面に返せるエラーと状態コードをまとめる。"""
    return JsonResponse({"error": message}, status=status)


def api[**P](
    view: Callable[Concatenate[HttpRequest, P], HttpResponse],
) -> Callable[Concatenate[HttpRequest, P], HttpResponse]:
    """図の操作に共通の認証とエラー処理を適用する。"""

    @wraps(view)
    def wrapped(request: HttpRequest, *args: P.args, **kwargs: P.kwargs) -> HttpResponse:
        if not request.user.is_authenticated:
            return error("ログインし直してください。", 401)
        if request.headers.get("X-Workspace-User") != str(request.user.pk):
            return error("アカウントが変更されました。", 403)
        try:
            return view(request, *args, **kwargs)
        except Invalid as exc:
            if view.__name__ == "import_file":
                logging.getLogger(__name__).warning("Workspace import refused: %s", exc)
            return error(str(exc), 400)
        except RequestDataTooBig:
            if view.__name__ == "import_file":
                logging.getLogger(__name__).warning("Workspace import refused: size limit")
            return error("1 MiB以内のデータを指定してください。", 413)

    return never_cache(wrapped)


def body(request: HttpRequest) -> dict[str, object]:
    """受信したJSONを大きさの制限内で読み取る。"""
    require(
        request.content_type == "application/json" and not request.headers.get("Content-Encoding")
    )
    length = request.META.get("CONTENT_LENGTH") or ""
    require(length.isascii() and length.isdigit() and len(length) < 12)
    if int(length) > MAX_BYTES:
        raise RequestDataTooBig()
    raw = request.read(MAX_BYTES + 1)
    require(len(raw) == int(length))
    return decode(raw)


def result(diagram: Diagram, status: int = 200) -> JsonResponse:
    """保存した図の識別子と版情報を返す。"""
    return JsonResponse(
        {"url": reverse("workspace_edit", args=[diagram.public_id]), "revision": diagram.revision},
        status=status,
    )


@login_required
@never_cache
@ensure_csrf_cookie
@require_GET
def index(request: HttpRequest) -> HttpResponse:
    """本人が保存した図を一覧表示する。"""
    diagrams = Diagram.objects.filter(user=request.user).defer("document")
    return render(
        request,
        "app/diagrams/list.html",
        {
            "diagrams": diagrams,
            "import_enabled": settings.WORKSPACE_IMPORT_ENABLED,
        },
    )


@login_required
@never_cache
@ensure_csrf_cookie
@require_GET
def editor(request: HttpRequest, uid: UUID | None = None) -> HttpResponse:
    """本人の図面を編集用に開く。"""
    diagram = get_object_or_404(Diagram, user=request.user, public_id=uid) if uid else None
    return render(request, "app/diagrams/editor.html", {"diagram": diagram})


@require_GET
def demo(request: HttpRequest) -> HttpResponse:
    """保存を行わずサンプルの図を編集できるようにする。"""
    return render(request, "app/diagrams/editor.html", {"is_demo": True})


@api
@require_GET
@ensure_csrf_cookie
def session(request: HttpRequest) -> JsonResponse:
    """作図中のセッションを確認する。"""

    return JsonResponse({"csrf": get_token(request)})


@api
@require_POST
def create(request: HttpRequest) -> JsonResponse:
    """新しい図を登録する。"""
    return result(create_diagram(signed_in_user(request), body(request)), 201)


@api
@require_POST
def import_file(request: HttpRequest, confirm: bool = False) -> JsonResponse:
    """共有された図を検証して取り込む。"""
    owner = signed_in_user(request)
    if not settings.WORKSPACE_IMPORT_ENABLED:
        return error("読み込みは現在利用できません。", 404)
    if not allow_import(owner):
        logging.getLogger(__name__).warning("Workspace import refused: rate limit")
        return error("しばらく待ってからお試しください。", 429)
    doc = body(request)
    if confirm:
        return result(create_diagram(owner, doc), 201)
    validate(doc)
    return JsonResponse({"preview": doc}, json_dumps_params={"ensure_ascii": False})


@api
@require_POST
def change(request: HttpRequest, uid: UUID, action: str) -> JsonResponse:
    """所有者と版を照合して図への変更を反映する。"""
    owner = signed_in_user(request)
    doc = body(request)
    if action == "save":
        validate(doc)
    elif action == "rename":
        require(set(doc) == {"title"})
        check_title(doc["title"])
    else:
        require(action == "patch" or (action in ("delete", "duplicate") and not doc))
    with transaction.atomic():
        lock_owner(owner)
        records = Diagram.objects.select_for_update()
        diagram = get_object_or_404(records, user=owner, public_id=uid)
        if request.headers.get("If-Match") != f'"{diagram.revision}"':
            return error("別の画面で更新されています。", 409)
        if action == "patch":
            doc = expand_changes(diagram.document, doc)
        if action == "delete":
            archive_and_delete(diagram, owner)
            return JsonResponse({"deleted": True})
        if action == "duplicate":
            copy = dict(diagram.document, title=diagram.title[:95] + " のコピー")
            return result(create_diagram(owner, copy), 201)
        if action == "rename":
            doc = dict(diagram.document, title=doc["title"])
            validate(doc)

        before = diagram.document
        title = doc["title"]
        if not isinstance(title, str):
            raise Invalid("図の名前を確認してください。")
        diagram.document, diagram.title = doc, title
        remember(diagram, before)
        diagram.revision += 1
        diagram.save(update_fields=["document", "title", "revision", "updated_at"])
        return result(diagram)
