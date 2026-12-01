"""The request's side of geoip: the country of the sender, noted with the participation."""
from app import geoip


def note(survey, response, given=None):
    """Look the participation's country and state up, once: called by runtime.step when a page was stored, so
    it happens with the request that agrees to take part and the conditions right behind the consent see the
    result. Nothing is kept of the address itself. given (test runs): (country, state) to take instead of the
    lookup. Dummy data are not looked up: they would all get the address of the researcher who creates them."""
    if not getattr(survey, "geo_ip", False) or getattr(response, "geo_country", 0) is not None:
        return  # also what only quacks like a participation (the separated section)
    if getattr(response, "source", "real") == "dummy":
        return
    consent = survey.consent_item
    if consent is None or (response.answers or {}).get(str(consent.id)) != "1":
        return  # not agreed (yet): the address is not touched
    if given is not None:
        response.geo_country, response.geo_state = given
        return
    from flask import has_request_context, request

    response.geo_country, response.geo_state = geoip.lookup(request.remote_addr) if has_request_context() else ("", "")
