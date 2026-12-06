from flask_jwt_extended import create_refresh_token



from app.models.revoked_token import RevokedToken

from app.utils import redis_utils





def _refresh_header(app, user):

    with app.app_context():

        token = create_refresh_token(identity=str(user.id))

    return {"Authorization": f"Bearer {token}"}





def test_logout_revokes_refresh_token_and_records_audit(app, client, user_factory):

    user = user_factory(username="logout_tester", role="subscriber")

    headers = _refresh_header(app, user)



    first = client.post("/auth/api/logout", headers=headers)

    assert first.status_code == 200



    with app.app_context():

        assert RevokedToken.query.filter_by(user_id=str(user.id)).count() == 1



    reused = client.post("/auth/api/logout", headers=headers)

    assert reused.status_code == 401





def test_logout_fails_closed_when_redis_unavailable(app, client, user_factory, monkeypatch):

    user = user_factory(username="logout_redis_down", role="subscriber")

    headers = _refresh_header(app, user)

    monkeypatch.setattr(redis_utils, "get_redis_client", lambda *a, **kw: None)



    res = client.post("/auth/api/logout", headers=headers)

    assert res.status_code == 503



    monkeypatch.undo()

    retry = client.post("/auth/api/logout", headers=headers)

    assert retry.status_code == 200





def test_logout_fails_closed_when_redis_raises(app, client, user_factory, monkeypatch):

    class BrokenRedis:

        def set(self, *args, **kwargs):

            raise RuntimeError("redis write timeout")



        def get(self, *args, **kwargs):

            raise RuntimeError("redis read timeout")



    user = user_factory(username="logout_redis_err", role="subscriber")

    headers = _refresh_header(app, user)

    monkeypatch.setattr(redis_utils, "get_redis_client", lambda *a, **kw: BrokenRedis())



    res = client.post("/auth/api/logout", headers=headers)

    assert res.status_code == 503





def test_access_token_fails_open_when_redis_unavailable(client, auth_headers, monkeypatch):

    monkeypatch.setattr(redis_utils, "get_redis_client", lambda *a, **kw: None)

    res = client.get("/api/v1/fintech/preferences", headers=auth_headers)

    assert res.status_code == 200

