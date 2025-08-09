import telegram_logger

class DummyResponse:
    status_code = 200


def test_notify_admins_extra_message(monkeypatch):
    calls = []

    def fake_post(url, data):
        calls.append((url, data))
        return DummyResponse()

    monkeypatch.setattr(telegram_logger, "requests", type("R", (), {"post": staticmethod(fake_post)}))
    monkeypatch.setattr(telegram_logger, "_TOKEN", "token")
    monkeypatch.setattr(telegram_logger, "_ADMIN_IDS", ["1"])

    telegram_logger.notify_admins("head", "details")

    assert len(calls) == 1
    assert calls[0][1]["text"] == "head\ndetails"
