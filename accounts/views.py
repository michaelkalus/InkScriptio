from django.shortcuts import redirect
from django.contrib.auth import logout as auth_logout
from django.contrib import messages


def logout(request):
    """Handle logout - POST logs out, GET redirects to login."""
    if request.method == 'POST':
        auth_logout(request)
        messages.success(request, 'You have been logged out.')
    return redirect('accounts:login')
