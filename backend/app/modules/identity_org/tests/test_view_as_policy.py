from app.modules.identity_org.services.identity_service import view_as_allowed


def test_view_as_is_only_enabled_for_development_and_test():
    assert view_as_allowed("development")
    assert view_as_allowed("test")
    assert view_as_allowed("dev")
    assert not view_as_allowed("production")
    assert not view_as_allowed("staging")

