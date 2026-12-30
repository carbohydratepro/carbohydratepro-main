from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from app.models import HomePreference
from app.panels import private_data

CARDS = {'context': '今日のひとこと・天気', 'money': '今月の収支', 'tasks': '今日のタスク',
         'habits': '今日の習慣', 'shopping': '買い物リスト', 'memos': '最近のメモ'}
THEMES = {'light': 'ライト', 'dark': 'ダーク', 'auto': '端末に合わせる'}


def settings_for(request):
    if not hasattr(request, '_home_pref'):
        pref = None
        if request.user.is_authenticated and not request.path.startswith('/demo/'):
            pref = getattr(request.user, 'home_preference', None)
        request._home_pref = {
            'theme': pref.theme if pref and pref.theme in THEMES else 'light',
            'cards': [key for key in pref.cards if key in CARDS] if pref else list(CARDS),
        }
    return request._home_pref


@login_required
@private_data
@require_http_methods(['GET', 'POST'])
def appearance(request: HttpRequest) -> HttpResponse:
    current = settings_for(request)
    error = ''
    if request.method == 'POST':
        if request.POST.get('owner') != str(request.user.pk):
            return HttpResponse('アカウントを確認してください。', status=409)
        keys = request.POST.getlist('order')
        visible = set(request.POST.getlist('show'))
        theme = request.POST.get('theme')
        if request.POST.get('reset') == '1':
            HomePreference.objects.filter(user=request.user).delete()
        elif sorted(keys) != sorted(CARDS) or not visible or visible - CARDS.keys() or theme not in THEMES:
            error = '表示するカードを1つ以上選んでください。'
        else:
            HomePreference.objects.update_or_create(user=request.user,
                defaults={'theme': theme, 'cards': [key for key in keys if key in visible]})
        if not error:
            messages.success(request, '表示設定を保存しました。')
            return redirect('dashboard')
    keys = current['cards'] + [k for k in CARDS if k not in current['cards']]
    return render(request, 'app/life/appearance.html', {
        'rows': [(key, CARDS[key], key in current['cards']) for key in keys],
        'theme': current['theme'], 'themes': THEMES.items(), 'error': error,
    })
