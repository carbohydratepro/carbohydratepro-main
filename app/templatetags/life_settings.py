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
