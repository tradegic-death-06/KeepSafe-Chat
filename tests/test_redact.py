from keepsafe_chat.redact import redact


def test_redact_secrets_and_pii():
    text = (
        "my password is hunter2 and key sk-abcdefghijklmnop1234 "
        "mail me at ravi@example.com call +91 98765 43210 "
        "card 4111 1111 1111 1111 token github_pat_11ABCDEFG0abcdefghij_klmnopqrstuvwxyz0123456789"
    )
    clean, counts = redact(text)
    for leak in ["hunter2", "sk-abcdefghijklmnop1234", "ravi@example.com", "98765 43210", "4111 1111", "github_pat_"]:
        assert leak not in clean
    assert {"PASSWORD", "API_KEY", "EMAIL", "PHONE", "CARD"} <= set(counts)


def test_redact_leaves_normal_text_alone():
    text = "In 2024 I wrote 3 scripts and 120 tests. Python is great."
    assert redact(text)[0] == text
