from app.tokens import generate_token, hash_token


def test_generate_token_returns_distinct_high_entropy_values():
    tokens = {generate_token() for _ in range(50)}
    assert len(tokens) == 50
    assert all(len(t) >= 32 for t in tokens)


def test_hash_token_is_deterministic_and_one_way():
    token = generate_token()
    assert hash_token(token) == hash_token(token)
    assert hash_token(token) != token


def test_hash_token_differs_for_different_tokens():
    assert hash_token(generate_token()) != hash_token(generate_token())
