import re
from dataclasses import replace

from ..validation import AppError, phone_number, text_field


NIGERIA = {
    "code": "NG", "name": "Nigeria", "issuingState": "NGA", "livenessRequired": True,
    "methods": [{"code": "BVN", "label": "BVN"}, {"code": "NIN", "label": "NIN"}],
}


def supported(settings):
    regions = {"NG": NIGERIA}
    if settings.kyc_mode != "didit" or not settings.didit_key or not isinstance(settings.kyc_regions, dict):
        return regions
    for code, values in settings.kyc_regions.items():
        if code == "NG" or not re.fullmatch(r"[A-Z]{2}", code) or not isinstance(values, dict):
            continue
        if not all(isinstance(values.get(key), str) and values[key].strip()
                   for key in ("name", "workflow", "issuingState", "phonePattern")):
            continue
        try:
            re.compile(values["phonePattern"])
        except re.error:
            continue
        label = values.get("methodLabel", "Identity document")
        if not isinstance(label, str) or not label:
            continue
        regions[code] = {**values, "code": code, "livenessRequired": values.get("livenessRequired") is not False,
                         "methods": [{"code": "DOCUMENT", "label": label}]}
    return regions


def public(settings):
    return [{key: region[key] for key in ("code", "name", "methods", "livenessRequired")}
            for region in supported(settings).values()]


def validate_phone(settings, country, data):
    if not isinstance(country, str) or country not in supported(settings):
        raise AppError(400, "Choose a supported country.")
    if country == "NG":
        return phone_number(data)
    phone = re.sub(r"[\s()-]", "", text_field(data, "phone", "phone number", 32))
    if not re.fullmatch(supported(settings)[country]["phonePattern"], phone):
        raise AppError(400, "Enter a phone number in the format supported for this country, including its country code.")
    return phone


def for_member(settings, member):
    country = (member["country"] or "NG") if member else "NG"
    region = supported(settings).get(country)
    if region is None:
        return None
    if country == "NG":
        method = member["identity_method"] if member else None
        workflow = {"BVN": settings.didit_bvn_workflow, "NIN": settings.didit_nin_workflow}.get(method)
        return replace(settings, didit_workflow=workflow or settings.didit_workflow)
    return replace(settings, didit_workflow=region["workflow"], identity_state=region["issuingState"],
                   liveness_required=region["livenessRequired"])
