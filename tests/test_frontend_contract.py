"""Keep the local practice server separate from the frontend API."""

from fastapi.routing import APIRoute, iter_route_contexts

BASE = "/api/v1/auth/email-verification"


def test_main_api_surface(app_factory):
    app = app_factory()
    routes = {
        (method, route.path)
        for route in iter_route_contexts(app.routes)
        if isinstance(route.original_route, APIRoute)
        for method in route.methods
    }
    assert routes == {
        ("GET", "/health"),
        ("GET", "/health/ready"),
        ("GET", f"{BASE}/confirm"),
        ("POST", f"{BASE}/confirm"),
        ("POST", f"{BASE}/request"),
        ("POST", f"{BASE}/resend"),
    }


def test_verification_contract(app_factory):
    schema = app_factory().openapi()
    models = schema["components"]["schemas"]
    assert models["VerificationMessage"]["required"] == ["message"]
    assert models["VerificationError"]["properties"]["detail"]["type"] == "string"
    for action, success in (("request", "202"), ("resend", "202"), ("confirm", "200")):
        path = schema["paths"][f"{BASE}/{action}"]
        assert set(path) == {"post"}
        responses = path["post"]["responses"]
        assert "Retry-After" in responses["429"]["headers"]
        for code in (success, "400", "413", "415", "422", "429", "503"):
            model = "VerificationMessage" if code == success else "VerificationError"
            body = responses[code]["content"]["application/json"]["schema"]
            assert body["$ref"] == f"#/components/schemas/{model}"
