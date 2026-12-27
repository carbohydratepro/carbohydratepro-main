"""ログイン中の画面切替と保存後の表示。画面データは毎回所有者のDBから取得する。"""
import json
import logging
from functools import wraps

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils.cache import add_never_cache_headers, patch_vary_headers
from django.views.decorators.gzip import gzip_page


def _same_user(request: HttpRequest) -> bool:
    return request.user.is_authenticated and request.headers.get('X-App-Owner') == str(request.user.pk)


def private_data(view):
    """ログイン後の読み取りAPIは、同一オリジンの場合のみ圧縮して返す。"""
    compressed = gzip_page(view)

    @wraps(view)
    def wrapped(request: HttpRequest, *args, **kwargs) -> HttpResponse:
        same = request.headers.get('Sec-Fetch-Site') == 'same-origin'
        handler = compressed if request.method == 'GET' and same else view
        response = handler(request, *args, **kwargs)
        add_never_cache_headers(response)
        return response
    return wrapped


def panel(view):
    """対応する一覧だけが本文の返却を許可する。通常遷移用のURL・HTMLも維持する。"""
    compressed = gzip_page(view)

    @wraps(view)
    def wrapped(request: HttpRequest, *args, **kwargs) -> HttpResponse:
        partial = request.headers.get('X-App-View') == '1'
        if partial and not _same_user(request):
            return HttpResponse(status=403)
        request.app_screen = view.__name__
        request.panel_template = 'app/_panel.html' if partial else 'app/base.html'
        # 同一オリジンの専用リクエストだけにDjango標準のランダムパディング付き圧縮を使用。
        handler = compressed if partial and request.headers.get('Sec-Fetch-Site') == 'same-origin' else view
        response = handler(request, *args, **kwargs)
        add_never_cache_headers(response)
        patch_vary_headers(response, ['X-App-View', 'X-Requested-With'])
        if partial:
            response['X-App-Owner'] = str(request.user.pk)
        return response
    return wrapped


def with_list(list_view):
    """更新に成功した時だけ一覧を同じ応答に含める。リクエストでビューを指定させない。"""
    def decorate(action):
        @wraps(action)
        def wrapped(request: HttpRequest, *args, **kwargs) -> HttpResponse:
            if request.method != 'POST' or request.headers.get('X-App-View') != '1':
                return action(request, *args, **kwargs)
            if not _same_user(request) or request.headers.get('X-Requested-With') != 'XMLHttpRequest':
                return HttpResponse(status=403)
            result = action(request, *args, **kwargs)
            if result.status_code != 200 or not result['Content-Type'].startswith('application/json'):
                return result
            if not json.loads(result.content).get('success'):
                return result
            try:
                return list_view(request)
            except Exception:
                # 保存は既に完了。描画の失敗で再送を促さない。
                logging.getLogger(__name__).warning('List refresh failed after %s', action.__name__)
                return JsonResponse({'success': True})
        return wrapped
    return decorate
