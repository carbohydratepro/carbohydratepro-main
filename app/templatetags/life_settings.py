from django import template

from app.life.preferences import settings_for

register = template.Library()


@register.simple_tag(takes_context=True)
def life_settings(context):
    return settings_for(context['request'])
