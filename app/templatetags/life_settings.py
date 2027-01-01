from django import template

from app.life.preferences import settings_for

register = template.Library()


@register.simple_tag(takes_context=True)
def life_settings(context):
    return settings_for(context['request'])


@register.simple_tag(takes_context=True)
def life_scope(context):
    from app.life.delivery import session_scope, recovery_scope
    request = context['request']
    if context.get('is_demo'):
        return {}
    return {'binding': session_scope(request, 'binding'), 'key': session_scope(request, 'storage'),
            'vault': recovery_scope(request, 'index'), 'recovery': recovery_scope(request, 'storage')}

@register.simple_tag(takes_context=True)
def quick_pins(context):
    from app.models import QuickTemplate
    return QuickTemplate.objects.filter(user=context['request'].user, pinned=True).order_by(
        'position','-pk').only('pk','title')[:3]


@register.simple_tag
def search_groups():
    return ('メモ','予定','ToDo','家計簿','買い物','習慣','料理','Workspace','振り返り','献立')


@register.simple_tag(takes_context=True)
def search_folders(context):
    from app.memo.models import MemoFolder
    user = context['request'].user
    if not user.is_authenticated:
        return []
    return MemoFolder.objects.filter(user=user).only('pk','name').order_by('name','pk')
