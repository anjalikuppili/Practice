from django import template
register = template.Library()

@register.filter
def to_range(start, end):
    return range(start, end)

@register.filter
def to_list(value):
    return range(1, int(value)+1)

@register.filter
def dict_get(d, key):
    try:
        return d.get(key)
    except Exception:
        return None

@register.filter
def subtract(value, arg):
    try:
        return int(value) - int(arg)
    except (ValueError, TypeError):
        return ''

@register.filter
def index(sequence, position):
    try:
        return sequence[int(position)]
    except (IndexError, ValueError, TypeError):
        return None
