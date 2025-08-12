import telegram_logger

class DummyResponse:
    status_code = 200

    def raise_for_status(self):
        pass


def test_notify_admins_extra_message(monkeypatch):
    calls = []

    def fake_post(url, data):
        calls.append((url, data))
        return DummyResponse()

    mock_requests = type(
        "R",
        (),
        {
            "post": staticmethod(fake_post),
            "RequestException": Exception,
        },
    )
    monkeypatch.setattr(telegram_logger, "requests", mock_requests)
    monkeypatch.setattr(telegram_logger, "_TOKEN", "token")
    monkeypatch.setattr(telegram_logger, "_ADMIN_IDS", ["1"])
    monkeypatch.setattr(telegram_logger, "_ENABLE_LOGS", True)

    telegram_logger.notify_admins("head", "details")

    assert len(calls) == 1
    assert calls[0][1]["text"] == "head\ndetails"
