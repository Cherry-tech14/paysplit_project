from urllib.parse import quote


def public_origin(settings):
    return settings.public_url or f"http://localhost:{settings.port}"


def setup_url(settings):
    destination = quote("/pages/dashboard.html#welcome", safe="")
    return f"{public_origin(settings)}/pages/login.html?next={destination}"


def confirmation_url(settings):
    return f"{public_origin(settings)}/pages/login.html?confirmed=1"
