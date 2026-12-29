from .models import UserRole


def user_permissions(request):

    permissions = {
        'customers': 0,
        'suppliers': 0,
        'materials': 0,
        'purchases': 0,
        'sales': 0,
        'inventory': 0,
        'accounting': 0,
        'reporting': 0,
    }

    if not request.user.is_authenticated:
        return {
            'permissions': permissions,
        }

    user_roles = UserRole.objects.filter(user_id=request.user).select_related('role')

    for user_role in user_roles:
        role = user_role.role

        for module in permissions.keys():
            current_permission = getattr(role, module)

            if current_permission > permissions[module]:
                permissions[module] = current_permission

    return {
        'permissions': permissions,
    }