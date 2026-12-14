import html
import re


URL = re.compile(r"https?://[^\s<>]+")
TRAILING_PUNCTUATION = ".,;:!?)]}"


def html_message(message):
    parts = []
    cursor = 0
    for match in URL.finditer(message):
        parts.append(html.escape(message[cursor:match.start()]))
        url = match.group(0)
        suffix = ""
        while url and url[-1] in TRAILING_PUNCTUATION:
            suffix = url[-1] + suffix
            url = url[:-1]
        escaped = html.escape(url, quote=True)
        parts.append(f'<a href="{escaped}" style="color:#0b6b3a;font-weight:600">{html.escape(url)}</a>')
        parts.append(html.escape(suffix))
        cursor = match.end()
    parts.append(html.escape(message[cursor:]))
    body = "".join(parts).replace("\n", "<br>\n")
    return (f'<div style="font-family:Arial,sans-serif;font-size:15px;line-height:1.6;'
            f'color:#111827">{body}</div>')
